"""Make the stub core's replay sequence and the expected RVFI trace from an ELF.

The stub core (stub_core.sv) executes nothing: it replays retirement records.
This script produces them by running the program on a small model of the
core: the RV32I instructions the stub test programs use, MUL, the Zicsr
instructions with the CSR set, write masks and counters of spec sections 4
and 5, traps (spec 1.1) and MRET. Every record carries the RVFI CSR fields
by the rules of spec 10.2 (R1, R2, W1, W2, W3). The HTIF host behaves like
the harness (spec section 6): it answers a syscall at the store to `tohost`
by clearing `tohost` and setting `fromhost` to 1.

Values that depend on timing on a real core are made up, so that the
co-simulation sync rules have something to do: `mcycle` starts at
0x00000000_ffffff00 and grows by 5 per record, `mhpmcounterN` grows by N per
record, and `marchid` reads 0 (spec section 4).

Loads outside RAM raise a load access fault, as the core's PMA check does.
Stores outside RAM are passed to the data port instead, so that the
harness's bus-error check can be tested.

Outputs, in OUT_DIR:
  seq.hex          records for $readmemh (format in stub_core.sv)
  trace-nret1.txt  expected trace for an NRET = 1 build (format in rvfi.h)
  trace-nret2.txt  expected trace for an NRET = 2 build
  expect.txt       how the run ends: "exit <code>", "error <reason>" or
                   "limit"; then the console text after a line "console:"
  records.json     per record: order, pc, insn and tags describing it, for
                   the tests that pick a packet to inject an error into

Records are paired for NRET = 2 greedily: a record joins the one before it
unless that one is a store (a store goes to the data port after its group
retires, as on the out-of-order core) or a trap (a trap is the youngest
packet in its cycle, spec 10.2), or either of the two is a serializing
instruction (it retires alone, spec 8.5 and 10.2). --pair-traps and
--pair-serializing each ignore one of the last two rules, to show that the
assertions on them fire (verification plan SVA-2).

--minstret-skew ORDER makes the model count one extra retired instruction
from record ORDER on, to show that a minstret difference is a mismatch and
not synced (verification plan INF-6).

Usage: make_seq.py [--max-records N] [--minstret-skew ORDER] [--pair-traps]
                   [--pair-serializing] ELF OUT_DIR
"""

import argparse
import json
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

RAM_BASE = 0x8000_0000
RAM_BYTES = 16 << 20
RESET_PC = 0x8000_0000
MASK32 = 0xFFFF_FFFF
MASK64 = (1 << 64) - 1
NUM_HPM = 6

OP_NONE, OP_LOAD, OP_STORE = 0, 1, 2

# RVFI CSRs in port order (rvfi.h): name, address, width.
PORT_CSRS = [
    ("mstatus", 0x300, 32),
    ("misa", 0x301, 32),
    ("mie", 0x304, 32),
    ("mtvec", 0x305, 32),
    ("mscratch", 0x340, 32),
    ("mepc", 0x341, 32),
    ("mcause", 0x342, 32),
    ("mtval", 0x343, 32),
    ("mip", 0x344, 32),
    ("mcycle", 0xB00, 64),
    ("minstret", 0xB02, 64),
]
I_MSTATUS, I_MISA, I_MIE, I_MTVEC, I_MSCRATCH, I_MEPC, I_MCAUSE, I_MTVAL, I_MIP = range(9)
I_MCYCLE, I_MINSTRET = 9, 10

MSTATUS_FIXED = 0x1800  # MPP = M
MSTATUS_MIE, MSTATUS_MPIE = 0x8, 0x80
MISA = 0x4000_1100
# Writable bits of the stored CSRs (spec section 4).
WRITABLE = {
    0x300: 0x88,
    0x304: 0x888,
    0x305: 0xFFFF_FFFD,
    0x340: MASK32,
    0x341: 0xFFFF_FFFC,
    0x342: MASK32,
    0x343: MASK32,
    0x7A8: 0x3F,
}
# CSRs that read a fixed value and ignore writes.
FIXED = {
    0x301: MISA,
    0x310: 0,
    0x320: 0,
    0x344: 0,
    0x7A0: 0,
    0x7A1: 0,
    0x7A2: 0,
    0x7A3: 0,
    0x7A4: 0,
}
READ_ONLY_IDS = {0xF11: 0, 0xF12: 0, 0xF13: 0, 0xF14: 0, 0xF15: 0}

CAUSE_ILLEGAL, CAUSE_BREAKPOINT, CAUSE_LOAD_FAULT, CAUSE_ECALL_M = 2, 3, 5, 11
MRET = 0x3020_0073


def load_elf(path: Path) -> tuple[dict[int, int], int, int]:
    """Return (memory bytes by address, tohost, fromhost) from a 32-bit RISC-V ELF."""
    data = path.read_bytes()
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        sys.exit(f"{path}: not a 32-bit little-endian ELF")
    (entry,) = struct.unpack_from("<I", data, 24)
    if entry != RESET_PC:
        sys.exit(f"{path}: entry {entry:#x} is not {RESET_PC:#x}")
    phoff, shoff = struct.unpack_from("<II", data, 28)
    phentsize, phnum, shentsize, shnum = struct.unpack_from("<HHHH", data, 42)
    mem: dict[int, int] = {}
    for i in range(phnum):
        p_type, off, _vaddr, paddr, filesz, memsz = struct.unpack_from(
            "<IIIIII", data, phoff + i * phentsize
        )
        if p_type != 1:
            continue
        for b in range(memsz):
            mem[paddr + b] = data[off + b] if b < filesz else 0
    syms: dict[str, int] = {}
    for i in range(shnum):
        sh = shoff + i * shentsize
        sh_type, _flags, _addr, off, size, link = struct.unpack_from("<IIIIII", data, sh + 4)
        if sh_type != 2:
            continue
        (stroff,) = struct.unpack_from("<I", data, shoff + link * shentsize + 16)
        for s in range(off, off + size, 16):
            name, value, _size, info = struct.unpack_from("<IIIB", data, s)
            if info >> 4 != 1:
                continue
            end = data.index(b"\0", stroff + name)
            syms[data[stroff + name : end].decode()] = value
    if "tohost" not in syms or "fromhost" not in syms:
        sys.exit(f"{path}: tohost or fromhost missing")
    return mem, syms["tohost"], syms["fromhost"]


def sext(value: int, bits: int) -> int:
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


def empty_csrs() -> list[list[int]]:
    return [[0, 0, 0, 0] for _ in PORT_CSRS]  # rmask, wmask, rdata, wdata


@dataclass
class Record:
    pc: int
    insn: int
    next_pc: int
    rd: int = 0
    rd_wdata: int = 0
    rs1: int = 0
    rs1_rdata: int = 0
    rs2: int = 0
    rs2_rdata: int = 0
    op: int = OP_NONE
    size: int = 2
    addr: int = 0
    mem_rdata: int = 0  # loaded bytes, unshifted (RVFI mem_rdata)
    store_data: int = 0
    trap: bool = False
    group: bool = False
    csr: list[list[int]] = field(default_factory=empty_csrs)
    tags: list[str] = field(default_factory=list)

    def mask(self) -> int:
        return (1 << (1 << self.size)) - 1

    def serializing(self) -> bool:
        """CSR accesses, ECALL, EBREAK, MRET, WFI, FENCE, FENCE.I (spec 8.5).
        An illegal instruction with one of these opcodes is not one of them."""
        if self.insn & 0x7F not in (0x0F, 0x73):
            return False
        return not self.trap or self.insn in (0x0000_0073, 0x0010_0073)


class Trap(Exception):
    def __init__(self, cause: int, tval: int):
        super().__init__(cause)
        self.cause, self.tval = cause, tval


@dataclass
class Model:
    mem: dict[int, int]
    tohost: int
    fromhost: int
    minstret_skew: int = -1
    regs: list[int] = field(default_factory=lambda: [0] * 32)
    pc: int = RESET_PC
    console: str = ""
    end: str = ""
    order: int = 0
    csrs: dict[int, int] = field(
        default_factory=lambda: {a: 0 for a in WRITABLE} | {0x300: MSTATUS_FIXED}
    )
    mcycle: int = 0x0000_0000_FFFF_FF00
    minstret: int = 0
    hpm: dict[int, int] = field(default_factory=lambda: {n: 0 for n in range(3, 3 + NUM_HPM)})

    # ------------------------------------------------------------ memory

    def read(self, addr: int, n: int) -> int:
        return sum(self.mem.get(addr + i, 0) << (8 * i) for i in range(n))

    def write(self, addr: int, n: int, value: int) -> None:
        for i in range(n):
            self.mem[addr + i] = (value >> (8 * i)) & 0xFF

    def synced(self, addr: int) -> bool:
        return self.tohost <= addr < self.tohost + 8 or self.fromhost <= addr < self.fromhost + 8

    def host(self, addr: int) -> None:
        """HTIF host action after a store, as the harness does it."""
        if addr & ~3 != self.tohost:
            return
        low = self.read(self.tohost, 4)
        if low == 0:
            return
        if self.read(self.tohost + 4, 4) != 0:
            self.end = "error unsupported HTIF device command"
        elif low & 1:
            self.end = f"exit {low >> 1}"
        else:
            if low % 8 or not RAM_BASE <= low <= RAM_BASE + RAM_BYTES - 64:
                self.end = "error HTIF syscall block outside RAM"
                return
            num, fd, buf, length = (self.read(low + 8 * i, 8) for i in range(4))
            if num != 64:
                self.end = f"error unsupported HTIF syscall {num}"
                return
            if fd != 1:
                self.end = f"error HTIF write to unsupported file descriptor {fd}"
                return
            if not (RAM_BASE <= buf and buf + length <= RAM_BASE + RAM_BYTES):
                self.end = "error HTIF write buffer outside RAM"
                return
            self.console += bytes(self.read(buf + i, 1) for i in range(length)).decode()
            self.write(self.tohost, 8, 0)
            self.write(self.fromhost, 8, 1)

    # -------------------------------------------------------------- CSRs

    def port_value(self, i: int) -> int:
        """Current value of RVFI CSR i (counters: full 64 bits)."""
        name, addr, _ = PORT_CSRS[i]
        if name == "mcycle":
            return self.mcycle
        if name == "minstret":
            return self.minstret
        return self.csr_read(addr)

    def csr_read(self, addr: int) -> int:
        """Value read by a CSR instruction; Trap if the CSR does not exist."""
        if addr in WRITABLE:
            return self.csrs[addr]
        if addr in FIXED:
            return FIXED[addr]
        if addr in READ_ONLY_IDS:
            return READ_ONLY_IDS[addr]
        if addr in (0xB00, 0xB80):
            return (self.mcycle >> (32 if addr & 0x80 else 0)) & MASK32
        if addr in (0xB02, 0xB82):
            return (self.minstret >> (32 if addr & 0x80 else 0)) & MASK32
        if 0xB03 <= addr <= 0xB1F or 0xB83 <= addr <= 0xB9F:
            n = addr & 0x1F
            return (self.hpm[n] >> (32 if addr & 0x80 else 0)) & MASK32 if n in self.hpm else 0
        if 0x323 <= addr <= 0x33F:
            n = addr - 0x320
            return n - 2 if n in self.hpm else 0  # fixed event IDs 1, 2, ...
        raise Trap(CAUSE_ILLEGAL, 0)

    def csr_write(self, addr: int, value: int) -> None:
        """Explicit write, legalized (spec section 4)."""
        if addr in WRITABLE:
            fixed = MSTATUS_FIXED if addr == 0x300 else 0
            self.csrs[addr] = (value & WRITABLE[addr]) | fixed
        elif addr in (0xB00, 0xB80):
            shift = 32 if addr & 0x80 else 0
            self.mcycle = (self.mcycle & ~(MASK32 << shift)) | (value << shift)
        elif addr in (0xB02, 0xB82):
            shift = 32 if addr & 0x80 else 0
            self.minstret = (self.minstret & ~(MASK32 << shift)) | (value << shift)
        elif 0xB03 <= addr <= 0xB1F or 0xB83 <= addr <= 0xB9F:
            n, shift = addr & 0x1F, 32 if addr & 0x80 else 0
            if n in self.hpm:
                self.hpm[n] = (self.hpm[n] & ~(MASK32 << shift)) | (value << shift)
        # Every other existing CSR ignores writes.

    # -------------------------------------------------------------- step

    def step(self) -> Record:
        pc = self.pc
        insn = self.read(pc, 4)
        if insn & 3 != 3:  # a 16-bit encoding: only its own bits (spec 1.1)
            insn &= 0xFFFF
        r = Record(pc=pc, insn=insn, next_pc=(pc + 4) & MASK32)
        before = [self.port_value(i) for i in range(len(PORT_CSRS))]
        for i in range(I_MCYCLE):  # R1
            r.csr[i] = [MASK32, 0, before[i], before[i]]
        counters_written = set()
        try:
            counters_written = self.execute(r, before)
        except Trap as t:
            self.take_trap(r, t, before)
        self.host_after(r)
        # Counters advance after the instruction, unless it wrote them.
        if "mcycle" not in counters_written:
            self.mcycle = (self.mcycle + 5) & MASK64
        if not r.trap and "minstret" not in counters_written:
            self.minstret = (self.minstret + 1) & MASK64
        if self.order + 1 == self.minstret_skew:
            self.minstret = (self.minstret + 1) & MASK64
        for n in self.hpm:
            self.hpm[n] = (self.hpm[n] + n) & MASK64
        self.order += 1
        self.pc = r.next_pc
        return r

    def take_trap(self, r: Record, t: Trap, before: list[int]) -> None:
        r.trap = True
        r.rd = r.rd_wdata = r.rs1 = r.rs1_rdata = r.rs2 = r.rs2_rdata = 0
        r.op, r.addr, r.mem_rdata, r.store_data = OP_NONE, 0, 0, 0
        for i in (I_MCYCLE, I_MINSTRET):  # a trapping CSR instruction still reads (R2)
            r.csr[i][1], r.csr[i][3] = 0, r.csr[i][2]
        for i in range(I_MCYCLE):
            r.csr[i][1], r.csr[i][3] = 0, before[i]
        mstatus = self.csrs[0x300]
        mie = mstatus & MSTATUS_MIE
        mstatus = (mstatus & ~(MSTATUS_MIE | MSTATUS_MPIE)) | (MSTATUS_MPIE if mie else 0)
        self.csrs[0x300] = mstatus
        self.csrs[0x341] = r.pc & WRITABLE[0x341]
        self.csrs[0x342] = t.cause
        self.csrs[0x343] = t.tval & MASK32
        for i, value in (
            (I_MEPC, self.csrs[0x341]),
            (I_MCAUSE, t.cause),
            (I_MTVAL, self.csrs[0x343]),
            (I_MSTATUS, mstatus),
        ):
            r.csr[i][1], r.csr[i][3] = MASK32, value  # W2
        r.next_pc = self.csrs[0x305] & ~3
        r.tags.append("trap")

    def host_after(self, r: Record) -> None:
        if r.trap or r.op == OP_NONE:
            return
        if r.op == OP_STORE:
            if not RAM_BASE <= r.addr < RAM_BASE + RAM_BYTES:
                self.end = f"error bus error at {r.addr:#010x}"
                return
            self.write(r.addr, 1 << r.size, r.store_data)
            self.host(r.addr)

    def execute(self, r: Record, before: list[int]) -> set[str]:
        """Execute one instruction into r; return the counters it wrote."""
        pc, insn = r.pc, r.insn
        opcode, rd = insn & 0x7F, (insn >> 7) & 0x1F
        f3, rs1, rs2, f7 = (insn >> 12) & 7, (insn >> 15) & 0x1F, (insn >> 20) & 0x1F, insn >> 25
        x = self.regs
        imm_i = sext(insn >> 20, 12)
        result = None
        written: set[str] = set()

        def uses(a: int, b: int | None = None) -> None:
            r.rs1, r.rs1_rdata = a, x[a]
            if b is not None:
                r.rs2, r.rs2_rdata = b, x[b]

        if opcode == 0x37:  # lui
            result = insn & 0xFFFFF000
        elif opcode == 0x17:  # auipc
            result = (pc + (insn & 0xFFFFF000)) & MASK32
        elif opcode == 0x6F:  # jal
            imm = sext(
                ((insn >> 31) << 20)
                | (((insn >> 12) & 0xFF) << 12)
                | (((insn >> 20) & 1) << 11)
                | (((insn >> 21) & 0x3FF) << 1),
                21,
            )
            result = (pc + 4) & MASK32
            r.next_pc = (pc + imm) & MASK32
        elif opcode == 0x13 and f3 in (0, 4, 6, 7):  # addi xori ori andi
            uses(rs1)
            a = x[rs1]
            result = {
                0: a + imm_i,
                4: a ^ (imm_i & MASK32),
                6: a | (imm_i & MASK32),
                7: a & (imm_i & MASK32),
            }[f3] & MASK32
        elif opcode == 0x33 and f3 == 0 and f7 in (0, 0x20):  # add sub
            uses(rs1, rs2)
            result = (x[rs1] + x[rs2] if f7 == 0 else x[rs1] - x[rs2]) & MASK32
        elif opcode == 0x33 and f3 == 0 and f7 == 1:  # mul
            uses(rs1, rs2)
            result = (x[rs1] * x[rs2]) & MASK32
        elif opcode == 0x03 and f3 in (0, 1, 2, 4, 5):  # loads
            uses(rs1)
            size = f3 & 3
            addr = (x[rs1] + imm_i) & MASK32
            if addr % (1 << size) != 0:
                sys.exit(f"pc {pc:#010x}: misaligned access, not supported by the stub")
            if not RAM_BASE <= addr < RAM_BASE + RAM_BYTES:
                raise Trap(CAUSE_LOAD_FAULT, addr)
            r.op, r.size, r.addr = OP_LOAD, size, addr
            raw = self.read(addr, 1 << size)
            r.mem_rdata = raw
            result = raw if f3 & 4 or size == 2 else sext(raw, 8 << size) & MASK32
            r.tags.append("load_synced" if self.synced(addr) else "load")
        elif opcode == 0x23 and f3 in (0, 1, 2):  # stores
            uses(rs1, rs2)
            imm_s = sext(((insn >> 25) << 5) | ((insn >> 7) & 0x1F), 12)
            r.op, r.size = OP_STORE, f3
            r.addr = (x[rs1] + imm_s) & MASK32
            if r.addr % (1 << r.size) != 0:
                sys.exit(f"pc {pc:#010x}: misaligned access, not supported by the stub")
            r.store_data = x[rs2] & ((1 << (8 << r.size)) - 1)
            r.tags.append("store_synced" if self.synced(r.addr) else "store")
        elif insn == 0x0000_0073:  # ecall
            raise Trap(CAUSE_ECALL_M, 0)
        elif insn == 0x0010_0073:  # ebreak
            raise Trap(CAUSE_BREAKPOINT, pc)
        elif insn == MRET:
            mstatus = self.csrs[0x300]
            mpie = mstatus & MSTATUS_MPIE
            mstatus = (mstatus & ~MSTATUS_MIE) | (MSTATUS_MIE if mpie else 0) | MSTATUS_MPIE
            self.csrs[0x300] = mstatus
            r.csr[I_MSTATUS][1], r.csr[I_MSTATUS][3] = MASK32, mstatus  # W2
            r.next_pc = self.csrs[0x341]
            r.tags.append("mret")
        elif opcode == 0x73 and f3 not in (0, 4):  # Zicsr
            written = self.csr_insn(r, insn, before)
            result = r.rd_wdata if rd != 0 else None
        else:
            raise Trap(CAUSE_ILLEGAL, insn)

        if result is not None and rd != 0:
            x[rd] = result
            r.rd, r.rd_wdata = rd, result
        return written

    def csr_insn(self, r: Record, insn: int, before: list[int]) -> set[str]:
        f3, rs1, rd, addr = (insn >> 12) & 7, (insn >> 15) & 0x1F, (insn >> 7) & 0x1F, insn >> 20
        writes = (f3 & 3) == 1 or rs1 != 0
        operand = rs1 if f3 & 4 else self.regs[rs1]
        if not f3 & 4:
            r.rs1, r.rs1_rdata = rs1, self.regs[rs1]
        counter = {0xB00: I_MCYCLE, 0xB80: I_MCYCLE, 0xB02: I_MINSTRET, 0xB82: I_MINSTRET}.get(addr)
        if counter is not None:  # R2, also for a write-only access
            r.csr[counter] = [MASK64, 0, before[counter], before[counter]]
        try:
            old = self.csr_read(addr)
            if writes and addr >> 10 == 3:
                raise Trap(CAUSE_ILLEGAL, 0)
        except Trap:
            raise Trap(CAUSE_ILLEGAL, insn) from None
        new = {1: operand, 2: old | operand, 3: old & ~operand & MASK32}[f3 & 3]
        r.tags.append(f"csr:{addr:03x}")
        if rd != 0:
            r.rd_wdata = old  # rd_wdata stays 0 when rd is x0 (spec 10.1)
            r.tags.append("csr_read")
        written: set[str] = set()
        if writes:
            r.tags.append("csr_write")
            port = [i for i, (_, a, _) in enumerate(PORT_CSRS) if a == addr]
            if counter is not None:
                shift = 32 if addr & 0x80 else 0
                c = r.csr[counter]
                c[1] = MASK32 << shift
                c[3] = (c[2] & ~c[1]) | (new << shift)
                written.add(PORT_CSRS[counter][0])
            elif port:
                c = r.csr[port[0]]
                c[1], c[3] = MASK32, new  # W1: the value before legalization
            self.csr_write(addr, new)
        return written


def flags(r: Record) -> int:
    return (
        r.rd
        | r.rs1 << 5
        | r.rs2 << 10
        | r.op << 15
        | r.size << 17
        | int(r.group) << 19
        | int(r.trap) << 20
        | 1 << 31
    )


def trace_line(r: Record, order: int, channel: int) -> str:
    s = (
        f"#{order} ch{channel} pc={r.pc:08x} next={r.next_pc:08x} insn={r.insn:08x}"
        f" rd=x{r.rd}:{r.rd_wdata:08x} rs1=x{r.rs1}:{r.rs1_rdata:08x}"
        f" rs2=x{r.rs2}:{r.rs2_rdata:08x}"
    )
    if r.op == OP_LOAD:
        s += f" mem=r@{r.addr:08x}:{r.mask():x}/0:{r.mem_rdata:08x}/00000000"
    elif r.op == OP_STORE:
        s += f" mem=w@{r.addr:08x}:0/{r.mask():x}:00000000/{r.store_data:08x}"
    else:
        s += " mem=-"
    if r.trap:
        s += " trap"
    for (name, _, width), (rmask, wmask, rdata, wdata) in zip(PORT_CSRS, r.csr, strict=True):
        if rmask == 0 and wmask == 0:
            continue
        d = width // 4
        s += f" csr.{name}={rmask:0{d}x}/{wmask:0{d}x}:{rdata:0{d}x}/{wdata:0{d}x}"
    return s


def record_words(r: Record) -> list[int]:
    words = [r.pc, flags(r), r.rd_wdata, r.next_pc, r.addr, r.store_data, r.rs1_rdata, r.rs2_rdata]
    for part in r.csr:
        for value in part:
            words += [value & MASK32, (value >> 32) & MASK32]
    return words


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--max-records", type=int, default=200)
    ap.add_argument("--minstret-skew", type=int, default=-1, metavar="ORDER")
    ap.add_argument("--pair-traps", action="store_true")
    ap.add_argument("--pair-serializing", action="store_true")
    ap.add_argument("elf", type=Path)
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args()

    mem, tohost, fromhost = load_elf(args.elf)
    model = Model(mem, tohost, fromhost, minstret_skew=args.minstret_skew)
    records: list[Record] = []
    while not model.end and len(records) < args.max_records:
        records.append(model.step())
    end = model.end or "limit"

    # Pair records for NRET = 2.
    def can_pair(a: Record, b: Record) -> bool:
        if a.op == OP_STORE or (a.trap and not args.pair_traps):
            return False
        return args.pair_serializing or not (a.serializing() or b.serializing())

    i = 0
    while i < len(records):
        if i + 1 < len(records) and can_pair(records[i], records[i + 1]):
            records[i + 1].group = True
            i += 2
        else:
            i += 1

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    words = []
    for r in records:
        words += record_words(r)
    words += [0] * len(record_words(Record(0, 0, 0)))
    (out / "seq.hex").write_text("".join(f"{w:08x}\n" for w in words))
    for nret in (1, 2):
        lines = [
            trace_line(r, order, 1 if nret == 2 and r.group else 0)
            for order, r in enumerate(records)
        ]
        (out / f"trace-nret{nret}.txt").write_text("".join(line + "\n" for line in lines))
    (out / "expect.txt").write_text(f"{end}\nconsole:\n{model.console}")
    info = [
        {
            "order": n,
            "pc": r.pc,
            "insn": r.insn,
            "rd": r.rd,
            "rs1": r.rs1,
            "rs2": r.rs2,
            "serializing": r.serializing(),
            "tags": r.tags,
        }
        for n, r in enumerate(records)
    ]
    (out / "records.json").write_text(json.dumps(info, indent=1) + "\n")
    print(f"{len(records)} records, end: {end}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

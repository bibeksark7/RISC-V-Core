"""Make the stub core's replay sequence and the expected RVFI trace from an ELF.

The stub core (stub_core.sv) executes nothing: it replays retirement records.
This script produces them by running the program on a small model of the
RV32I instructions the stub test programs use, with an HTIF host that
behaves like the harness (spec section 6): it answers a syscall at the store
to `tohost` by clearing `tohost` and setting `fromhost` to 1.

Outputs, in OUT_DIR:
  seq.hex          records for $readmemh (format in stub_core.sv)
  trace-nret1.txt  expected trace for an NRET = 1 build (format in rvfi.h)
  trace-nret2.txt  expected trace for an NRET = 2 build
  expect.txt       how the run ends: "exit <code>", "error <reason>" or
                   "limit"; then the console text after a line "console:"

Records are paired for NRET = 2 greedily: a record joins the one before it
when that one starts a group and is not a store (a store goes to the data
port after its group retires, as on the real cores).

Usage: make_seq.py [--max-records N] ELF OUT_DIR
"""

import argparse
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

RAM_BASE = 0x8000_0000
RAM_BYTES = 16 << 20
RESET_PC = 0x8000_0000
MASK32 = 0xFFFF_FFFF

OP_NONE, OP_LOAD, OP_STORE = 0, 1, 2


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
    group: bool = False

    def mask(self) -> int:
        return (1 << (1 << self.size)) - 1


@dataclass
class Model:
    mem: dict[int, int]
    tohost: int
    fromhost: int
    regs: list[int] = field(default_factory=lambda: [0] * 32)
    pc: int = RESET_PC
    console: str = ""
    end: str = ""

    def read(self, addr: int, n: int) -> int:
        return sum(self.mem.get(addr + i, 0) << (8 * i) for i in range(n))

    def write(self, addr: int, n: int, value: int) -> None:
        for i in range(n):
            self.mem[addr + i] = (value >> (8 * i)) & 0xFF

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

    def step(self) -> Record:
        pc = self.pc
        insn = self.read(pc, 4)
        opcode, rd = insn & 0x7F, (insn >> 7) & 0x1F
        f3, rs1, rs2, f7 = (insn >> 12) & 7, (insn >> 15) & 0x1F, (insn >> 20) & 0x1F, insn >> 25
        x = self.regs
        imm_i = sext(insn >> 20, 12)
        r = Record(pc=pc, insn=insn, next_pc=(pc + 4) & MASK32)
        result = None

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
        elif opcode == 0x03 and f3 in (0, 1, 2, 4, 5):  # loads
            uses(rs1)
            r.op, r.size = OP_LOAD, f3 & 3
            r.addr = (x[rs1] + imm_i) & MASK32
            raw = self.read(r.addr, 1 << r.size)
            r.mem_rdata = raw
            result = raw if f3 & 4 or r.size == 2 else sext(raw, 8 << r.size) & MASK32
        elif opcode == 0x23 and f3 in (0, 1, 2):  # stores
            uses(rs1, rs2)
            imm_s = sext(((insn >> 25) << 5) | ((insn >> 7) & 0x1F), 12)
            r.op, r.size = OP_STORE, f3
            r.addr = (x[rs1] + imm_s) & MASK32
            r.store_data = x[rs2] & ((1 << (8 << r.size)) - 1)
        else:
            sys.exit(f"pc {pc:#010x}: instruction {insn:08x} is not supported by the model")

        if r.op != OP_NONE and r.addr % (1 << r.size) != 0:
            sys.exit(f"pc {pc:#010x}: misaligned access, not supported by the stub")
        if r.op != OP_NONE and not RAM_BASE <= r.addr < RAM_BASE + RAM_BYTES:
            self.end = f"error bus error at {r.addr:#010x}"
        elif r.op == OP_STORE:
            self.write(r.addr, 1 << r.size, r.store_data)
            self.host(r.addr)
        if result is not None and rd != 0:
            x[rd] = result
            r.rd, r.rd_wdata = rd, result
        self.pc = r.next_pc
        return r


def flags(r: Record) -> int:
    return (
        r.rd | r.rs1 << 5 | r.rs2 << 10 | r.op << 15 | r.size << 17 | int(r.group) << 19 | 1 << 31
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
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--max-records", type=int, default=200)
    ap.add_argument("elf", type=Path)
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args()

    mem, tohost, fromhost = load_elf(args.elf)
    model = Model(mem, tohost, fromhost)
    records: list[Record] = []
    while not model.end and len(records) < args.max_records:
        records.append(model.step())
    end = model.end or "limit"

    # Pair records for NRET = 2.
    i = 0
    while i < len(records):
        if records[i].op != OP_STORE and i + 1 < len(records):
            records[i + 1].group = True
            i += 2
        else:
            i += 1

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    words = []
    for r in records:
        words += [
            r.pc,
            flags(r),
            r.rd_wdata,
            r.next_pc,
            r.addr,
            r.store_data,
            r.rs1_rdata,
            r.rs2_rdata,
        ]
    words += [0] * 8
    (out / "seq.hex").write_text("".join(f"{w:08x}\n" for w in words))
    for nret in (1, 2):
        lines = [
            trace_line(r, order, 1 if nret == 2 and r.group else 0)
            for order, r in enumerate(records)
        ]
        (out / f"trace-nret{nret}.txt").write_text("".join(line + "\n" for line in lines))
    (out / "expect.txt").write_text(f"{end}\nconsole:\n{model.console}")
    print(f"{len(records)} records, end: {end}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

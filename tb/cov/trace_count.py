"""Count the coverage bins of tb/cov/rvfi_cov.sv again, from an RVFI trace.

This is a second implementation of the same bins, written from the verification plan
(section 4) and the ISA manual. It shares no code with the SystemVerilog one: it has its
own decoding tables, and reads the text of the trace instead of the signals of the port.
scripts/coverage.py requires both to give the same count for every bin.

BINS is the name of every bin: <group>.<coverpoint>.<bin>, with one part per axis for a
cross. count_trace() returns how often each was hit; bins without a hit are missing.
"""

from collections import Counter
from collections.abc import Iterable, Iterator
from functools import cache
from itertools import product

RAM = range(0x8000_0000, 0x8100_0000)

# Name: funct3 and the upper seven bits, for the opcodes OP, OP-IMM and others.
OP = {
    "add": (0, 0), "sub": (0, 32), "sll": (1, 0), "slt": (2, 0), "sltu": (3, 0),
    "xor": (4, 0), "srl": (5, 0), "sra": (5, 32), "or": (6, 0), "and": (7, 0),
}  # fmt: skip
M = {n: (i, 1) for i, n in enumerate(("mul", "mulh", "mulhsu", "mulhu"))}
M |= {n: (i + 4, 1) for i, n in enumerate(("div", "divu", "rem", "remu"))}
OP_IMM = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
SHIFT_IMM = {"slli": (1, 0), "srli": (5, 0), "srai": (5, 32)}
LOAD = {"lb": 0, "lh": 1, "lw": 2, "lbu": 4, "lhu": 5}
STORE = {"sb": 0, "sh": 1, "sw": 2}
BRANCH = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}
CSR = {"csrrw": 1, "csrrs": 2, "csrrc": 3, "csrrwi": 5, "csrrsi": 6, "csrrci": 7}
FIXED = {0x73: "ecall", 0x0010_0073: "ebreak", 0x3020_0073: "mret", 0x1050_0073: "wfi"}

DECODE = {(0x33, f3, f7): n for n, (f3, f7) in (OP | M).items()}
DECODE |= {(0x13, f3, f7): n for n, (f3, f7) in SHIFT_IMM.items()}
for opcode, table in ((0x13, OP_IMM), (0x03, LOAD), (0x23, STORE), (0x63, BRANCH), (0x73, CSR)):
    DECODE |= {(opcode, f3, None): n for n, f3 in table.items()}
DECODE |= {(0x67, 0, None): "jalr", (0x0F, 0, None): "fence", (0x0F, 1, None): "fence_i"}
DECODE |= {(0x37, None, None): "lui", (0x17, None, None): "auipc", (0x6F, None, None): "jal"}

SIZE = {"lb": 1, "lbu": 1, "sb": 1, "lh": 2, "lhu": 2, "sh": 2, "lw": 4, "sw": 4}
CORNER = {0: "zero", 0xFFFF_FFFF: "minus_one", 0x8000_0000: "min", 0x7FFF_FFFF: "max"}
CAUSE = {
    0: "insn_misaligned", 1: "insn_fault", 2: "illegal_insn", 3: "breakpoint",
    4: "load_misaligned", 5: "load_fault", 6: "store_misaligned", 7: "store_fault", 11: "ecall_m",
}  # fmt: skip

READ_ONLY = {
    0xF11: "mvendorid", 0xF12: "marchid", 0xF13: "mimpid", 0xF14: "mhartid", 0xF15: "mconfigptr",
}  # fmt: skip
CSR_NAMES = READ_ONLY | {
    0x300: "mstatus", 0x301: "misa", 0x304: "mie", 0x305: "mtvec", 0x310: "mstatush",
    0x320: "mcountinhibit", 0x340: "mscratch", 0x341: "mepc", 0x342: "mcause", 0x343: "mtval",
    0x344: "mip", 0x7A0: "tselect", 0x7A1: "tdata1", 0x7A2: "tdata2", 0x7A3: "tdata3",
    0x7A4: "tinfo", 0x7A8: "mcontext",
    0xB00: "mcycle", 0xB02: "minstret", 0xB80: "mcycleh", 0xB82: "minstreth",
}  # fmt: skip
for n in range(3, 32):
    CSR_NAMES |= {0x320 + n: f"mhpmevent{n}", 0xB00 + n: f"mhpmcounter{n}"}
    CSR_NAMES |= {0xB80 + n: f"mhpmcounter{n}h"}

RR = (*OP, *M)
RI = (*OP_IMM, *SHIFT_IMM)
WITH_RD = {*RR, *RI, *LOAD, *CSR, "jalr", "jal", "lui", "auipc"}
RD_IS_RS1 = {*RR, *RI, *LOAD, "csrrw", "csrrs", "csrrc", "jalr"}
RS1_IS_RS2 = {*RR, *STORE, *BRANCH}
MISALIGNED = ("lh", "lhu", "lw", "sh", "sw")
EDGES = ("first", "last", "below_ram", "above_ram")


def all_bins() -> Iterator[str]:
    def names(prefix: str, *axes: Iterable[str]) -> Iterator[str]:
        return (".".join((prefix, *parts)) for parts in product(*axes))

    corners = CORNER.values()
    yield from names("insn.retired", {*DECODE.values(), *FIXED.values()})
    yield from names("operand.corner_rr", RR, corners, corners)
    yield from names("operand.corner_ri", RI, corners)
    yield from names("operand.rd_x0", WITH_RD)
    yield from names("operand.rs1_is_rs2", RS1_IS_RS2)
    yield from names("operand.rd_is_rs1", RD_IS_RS1)
    yield from names("csr.access", CSR, CSR_NAMES.values())
    yield from names("csr.write_traps", CSR, READ_ONLY.values())
    yield from names("csr.absent", ("read", "write"))
    yield from names("control.branch", BRANCH, ("taken", "not_taken"), ("forward", "backward"))
    yield from names("control.jal", ("forward", "backward"))
    yield from names("control.jalr", ("even_sum", "odd_sum"))
    yield from names("control.misaligned_traps", (*BRANCH, "jal", "jalr"))
    yield from names("control.misaligned_not_taken", BRANCH)
    yield from names("trap.cause", CAUSE.values())
    yield from names("trap.misaligned_access", MISALIGNED)
    yield from names("trap.access_fault", SIZE)
    yield from names("trap.misaligned_and_outside", MISALIGNED)
    yield from names(
        "trap.illegal", ("low_00", "low_01", "low_10", "long_prefix", "csr", "system", "other")
    )
    yield from names("memory.offset", SIZE, ("at_0", "at_1", "at_2", "at_3"))
    yield from names("memory.boundary", SIZE, EDGES)
    yield from names("memory.after_store", ("exact", "inside", "partial", "same_word"))
    yield from names("fetch.boundary", EDGES)
    yield from names("counter.read_64", ("mcycle", "minstret"), ("once", "repeated"))


BINS = {name.replace("mcycle.", "mcycle_").replace("minstret.", "minstret_") for name in all_bins()}


@cache
def decode(insn: int) -> str:
    """The name of an instruction, or an empty string."""
    opcode, f3, f7 = insn & 0x7F, insn >> 12 & 7, insn >> 25
    for key in ((opcode, f3, f7), (opcode, f3, None), (opcode, None, None)):
        if key in DECODE:
            return DECODE[key]
    return FIXED.get(insn, "")


def signed(value: int, bits: int = 32) -> int:
    return value - (1 << bits) if value >> (bits - 1) else value


@cache
def immediate(insn: int, name: str) -> int:
    if name in BRANCH:
        value = insn >> 31 << 12 | (insn >> 7 & 1) << 11 | (insn >> 25 & 63) << 5
        return signed(value | (insn >> 8 & 15) << 1, 13)
    if name == "jal":
        value = insn >> 31 << 20 | (insn >> 12 & 255) << 12 | (insn >> 20 & 1) << 11
        return signed(value | (insn >> 21 & 1023) << 1, 21)
    if name in STORE:
        return signed(insn >> 25 << 5 | insn >> 7 & 31, 12)
    return signed(insn >> 20, 12)


@cache
def fixed_bins(insn: int, name: str, trap: bool) -> tuple[str, ...]:
    """The bins that depend only on the instruction and on whether it trapped."""
    bins = []
    rd, rs1, rs2 = insn >> 7 & 31, insn >> 15 & 31, insn >> 20 & 31
    if trap == (name in ("ecall", "ebreak")) and name:
        bins.append(f"insn.retired.{name}")
    if not trap:
        if name in WITH_RD and rd == 0:
            bins.append(f"operand.rd_x0.{name}")
        if name in RS1_IS_RS2 and rs1 == rs2:
            bins.append(f"operand.rs1_is_rs2.{name}")
        if name in RD_IS_RS1 and rd == rs1 != 0:
            bins.append(f"operand.rd_is_rs1.{name}")
    if name in CSR:
        address = insn >> 20
        writes = name in ("csrrw", "csrrwi") or rs1 != 0
        if not trap:
            # A legal access to a CSR that is not listed would be an error of the core.
            bins.append(f"csr.access.{name}.{CSR_NAMES[address]}")
        elif address not in CSR_NAMES:
            bins.append(f"csr.absent.{'write' if writes else 'read'}")
        elif address in READ_ONLY and writes:
            bins.append(f"csr.write_traps.{name}.{READ_ONLY[address]}")
    return tuple(bins)


def is_taken(name: str, a: int, b: int) -> bool:
    if name in ("blt", "bge"):
        a, b = signed(a), signed(b)
    less, equal = a < b, a == b
    if name in ("beq", "bne"):
        return equal == (name == "beq")
    return less == (name in ("blt", "bltu"))


def edge(address: int, size: int) -> str:
    if address == RAM.start:
        return "first"
    if address + size == RAM.stop:
        return "last"
    if address + size == RAM.start:
        return "below_ram"
    return "above_ram" if address == RAM.stop else ""


def illegal_kind(insn: int) -> str:
    if insn & 3 != 3:
        return f"low_{insn & 3:02b}"
    if insn & 31 == 31:
        return "long_prefix"
    if insn & 0x7F == 0x73:
        return "csr" if insn >> 12 & 3 else "system"
    return "other"


def count_trace(lines: Iterable[str]) -> Counter[str]:
    count: Counter[str] = Counter()
    seen: Counter[tuple[int, str, bool]] = Counter()
    # Each counter read of the last three packets: (address, value, pc), or None.
    history: tuple = (None, None, None)
    stored: range | None = None  # bytes that the packet before this one stored

    for line in lines:
        words = line.split(" ", 9)
        pc, insn = int(words[2][3:], 16), int(words[4][5:], 16)
        trap = words[9].startswith("trap ")
        name = decode(insn)
        seen[insn, name, trap] += 1
        last_store, stored = stored, None
        read = None
        if pc in (RAM.start, RAM.start - 4, RAM.stop - 4, RAM.stop):
            count[f"fetch.boundary.{edge(pc, 4)}"] += 1

        if name in RR or name in RI:
            a = CORNER.get(int(words[6].partition(":")[2], 16))
            if a and name in RI:
                count[f"operand.corner_ri.{name}.{a}"] += 1
            elif a:
                b = CORNER.get(int(words[7].partition(":")[2], 16))
                if b:
                    count[f"operand.corner_rr.{name}.{a}.{b}"] += 1

        elif name in SIZE:
            size, load = SIZE[name], name in LOAD
            address = int(words[6].partition(":")[2], 16) + immediate(insn, name) & 0xFFFF_FFFF
            in_ram = address in RAM and address + size - 1 in RAM
            misaligned = address % size != 0
            if in_ram:
                count[f"memory.offset.{name}.at_{address % 4}"] += 1
            where = "" if misaligned else edge(address, size)
            if where:
                count[f"memory.boundary.{name}.{where}"] += 1
            if trap:
                kind = "misaligned_and_outside" if misaligned and not in_ram else ""
                if kind:
                    count[f"trap.{kind}.{name}"] += 1
                if misaligned:
                    count[f"trap.misaligned_access.{name}"] += 1
                elif not in_ram:
                    count[f"trap.access_fault.{name}"] += 1
            elif not load:
                stored = range(address, address + size)
            elif last_store and address // 4 == last_store.start // 4:
                mine = set(range(address, address + size))
                common = mine & set(last_store)
                if not common:
                    count["memory.after_store.same_word"] += 1
                elif common != mine:
                    count["memory.after_store.partial"] += 1
                elif len(last_store) == size:
                    count["memory.after_store.exact"] += 1
                else:
                    count["memory.after_store.inside"] += 1

        elif name in BRANCH:
            a, b = (int(w.partition(":")[2], 16) for w in words[6:8])
            offset, taken = immediate(insn, name), is_taken(name, a, b)
            if not trap:
                direction = "backward" if offset < 0 else "forward"
                count[f"control.branch.{name}.{'taken' if taken else 'not_taken'}.{direction}"] += 1
            if offset % 4 and not taken:
                count[f"control.misaligned_not_taken.{name}"] += 1
            if offset % 4 and taken and trap:
                count[f"control.misaligned_traps.{name}"] += 1
            if name == "bne" and None not in history:
                (high, first, top), (low, _, _), (again, second, _) = history
                counter = {0xB80: "mcycle", 0xB82: "minstret"}.get(high)
                loop = again == high and low == high - 0x80 and top == pc - 12 == pc + offset
                if counter and loop:
                    jumps = int(words[3][5:], 16) == top
                    if jumps == (first != second):
                        count[f"counter.read_64.{counter}_{'repeated' if jumps else 'once'}"] += 1

        elif name == "jal":
            offset = immediate(insn, name)
            if not trap:
                count[f"control.jal.{'backward' if offset < 0 else 'forward'}"] += 1
            elif offset % 4:
                count["control.misaligned_traps.jal"] += 1

        elif name == "jalr":
            total = int(words[6].partition(":")[2], 16) + immediate(insn, name)
            if not trap:
                count[f"control.jalr.{'odd_sum' if total & 1 else 'even_sum'}"] += 1
            elif total & 2:
                count["control.misaligned_traps.jalr"] += 1

        elif name in CSR and not trap and name not in ("csrrw", "csrrwi") and not insn >> 15 & 31:
            read = (insn >> 20, int(words[5].partition(":")[2], 16), pc)

        if trap:
            cause = int(line.partition(" csr.mcause=")[2].split(" ", 1)[0].rpartition("/")[2], 16)
            count[f"trap.cause.{CAUSE[cause]}"] += 1
            if cause == 2:
                count[f"trap.illegal.{illegal_kind(insn)}"] += 1
        history = (history[1], history[2], read)

    for (insn, name, trap), n in seen.items():
        for bin_name in fixed_bins(insn, name, trap):
            count[bin_name] += n
    return count

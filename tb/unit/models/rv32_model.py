"""Python model of the instructions the core implements: RV32IM, Zicsr,
Zifencei, MRET and WFI in machine mode (spec section 1).

Written from the instruction listings of the RISC-V manual as a table of
encodings, not from the RTL, and checked against Spike on random instructions
(tb/unit/decoder/test_spike_sample.py). Values are unsigned 32-bit integers.
"""

from dataclasses import dataclass

M32 = 0xFFFF_FFFF

# (name, mask, match, format). An instruction word belongs to the entry whose
# match equals word & mask; a word without an entry is illegal.
OPCODE, FUNCT3, FUNCT7, ALL = 0x7F, 0x707F, 0xFE00707F, M32


def _r(funct7: int, funct3: int) -> int:
    return funct7 << 25 | funct3 << 12 | 0x33


TABLE = [
    ("lui", OPCODE, 0x37, "U"),
    ("auipc", OPCODE, 0x17, "U"),
    ("jal", OPCODE, 0x6F, "J"),
    ("jalr", FUNCT3, 0x0067, "I"),
    *((n, FUNCT3, f3 << 12 | 0x63, "B") for n, f3 in
      [("beq", 0), ("bne", 1), ("blt", 4), ("bge", 5), ("bltu", 6), ("bgeu", 7)]),
    *((n, FUNCT3, f3 << 12 | 0x03, "I") for n, f3 in
      [("lb", 0), ("lh", 1), ("lw", 2), ("lbu", 4), ("lhu", 5)]),
    *((n, FUNCT3, f3 << 12 | 0x23, "S") for n, f3 in [("sb", 0), ("sh", 1), ("sw", 2)]),
    *((n, FUNCT3, f3 << 12 | 0x13, "I") for n, f3 in
      [("addi", 0), ("slti", 2), ("sltiu", 3), ("xori", 4), ("ori", 6), ("andi", 7)]),
    ("slli", FUNCT7, 0x0000_1013, "I"),
    ("srli", FUNCT7, 0x0000_5013, "I"),
    ("srai", FUNCT7, 0x4000_5013, "I"),
    *((n, FUNCT7, _r(0x00, f3), "R") for f3, n in
      enumerate(["add", "sll", "slt", "sltu", "xor", "srl", "or", "and"])),
    ("sub", FUNCT7, _r(0x20, 0), "R"),
    ("sra", FUNCT7, _r(0x20, 5), "R"),
    *((n, FUNCT7, _r(0x01, f3), "R") for f3, n in
      enumerate(["mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"])),
    ("fence", FUNCT3, 0x000F, "-"),
    ("fence.i", FUNCT3, 0x100F, "-"),
    ("ecall", ALL, 0x0000_0073, "-"),
    ("ebreak", ALL, 0x0010_0073, "-"),
    ("mret", ALL, 0x3020_0073, "-"),
    ("wfi", ALL, 0x1050_0073, "-"),
    *((n, FUNCT3, f3 << 12 | 0x73, "CSR") for n, f3 in
      [("csrrw", 1), ("csrrs", 2), ("csrrc", 3)]),
    *((n, FUNCT3, f3 << 12 | 0x73, "CSRI") for n, f3 in
      [("csrrwi", 5), ("csrrsi", 6), ("csrrci", 7)]),
]  # fmt: skip


@dataclass
class Insn:
    name: str = "illegal"
    rs1: int = 0  # register numbers are 0 when the instruction has no such field
    rs2: int = 0
    rd: int = 0
    imm: int = 0
    csr: int = 0
    csr_write: bool = False


def sext(value: int, bits: int) -> int:
    return (value - (1 << bits) if value >> (bits - 1) & 1 else value) & M32


def signed(v: int) -> int:
    return v - (1 << 32) if v >> 31 else v


def bits(word: int, hi: int, lo: int) -> int:
    return word >> lo & ((1 << (hi - lo + 1)) - 1)


def insn_bits(word: int) -> int:
    """The instruction bits reported for a word (spec 1.1)."""
    return word if word & 3 == 3 else word & 0xFFFF


def decode(word: int) -> Insn:
    entry = next((e for e in TABLE if word & e[1] == e[2]), None)
    if entry is None:
        return Insn()
    name, _, _, form = entry
    rs1, rs2, rd = bits(word, 19, 15), bits(word, 24, 20), bits(word, 11, 7)
    match form:
        case "R":
            return Insn(name, rs1, rs2, rd)
        case "I":
            return Insn(name, rs1, 0, rd, sext(bits(word, 31, 20), 12))
        case "S":
            return Insn(name, rs1, rs2, 0, sext(bits(word, 31, 25) << 5 | rd, 12))
        case "B":
            imm = bits(word, 31, 31) << 12 | bits(word, 7, 7) << 11
            imm |= bits(word, 30, 25) << 5 | bits(word, 11, 8) << 1
            return Insn(name, rs1, rs2, 0, sext(imm, 13))
        case "U":
            return Insn(name, 0, 0, rd, word & 0xFFFF_F000)
        case "J":
            imm = bits(word, 31, 31) << 20 | bits(word, 19, 12) << 12
            imm |= bits(word, 20, 20) << 11 | bits(word, 30, 21) << 1
            return Insn(name, 0, 0, rd, sext(imm, 21))
        case "CSR" | "CSRI":
            use_imm = form == "CSRI"
            write = name.startswith("csrrw") or rs1 != 0
            return Insn(
                name, 0 if use_imm else rs1, 0, rd, rs1 if use_imm else 0, word >> 20, write
            )
    return Insn(name)


def alu(name: str, a: int, b: int) -> int:
    match name:
        case "add":
            return (a + b) & M32
        case "sub":
            return (a - b) & M32
        case "sll":
            return a << (b & 31) & M32
        case "slt":
            return int(signed(a) < signed(b))
        case "sltu":
            return int(a < b)
        case "xor":
            return a ^ b
        case "srl":
            return a >> (b & 31)
        case "sra":
            return signed(a) >> (b & 31) & M32
        case "or":
            return a | b
        case "and":
            return a & b
    raise ValueError(name)


def branch(name: str, a: int, b: int) -> bool:
    match name:
        case "beq":
            return a == b
        case "bne":
            return a != b
        case "blt":
            return signed(a) < signed(b)
        case "bge":
            return signed(a) >= signed(b)
        case "bltu":
            return a < b
        case "bgeu":
            return a >= b
    raise ValueError(name)


def muldiv(name: str, a: int, b: int) -> int:
    match name:
        case "mul":
            return a * b & M32
        case "mulh":
            return signed(a) * signed(b) >> 32 & M32
        case "mulhsu":
            return signed(a) * b >> 32 & M32
        case "mulhu":
            return a * b >> 32
        case "divu":
            return a // b if b else M32
        case "remu":
            return a % b if b else a
        case "div" | "rem":
            if b == 0:
                return M32 if name == "div" else a
            # Python rounds down; RISC-V rounds towards zero.
            q = abs(signed(a)) // abs(signed(b))
            if (signed(a) < 0) != (signed(b) < 0):
                q = -q
            return (q if name == "div" else signed(a) - q * signed(b)) & M32
    raise ValueError(name)

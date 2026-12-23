"""cocotb tests for rtl/common/decoder.sv against the Python model (PIPE-6)."""

import random

import cocotb
from cocotb.triggers import Timer
from rv32_model import TABLE, Insn, decode, insn_bits

# core_pkg::decoded_t, most significant field first.
FIELDS = [
    ("cls", 4), ("alu_op", 4), ("alu_a", 2), ("alu_b", 2), ("branch_op", 3), ("muldiv_op", 3),
    ("mem_size", 2), ("mem_unsigned", 1), ("csr_op", 2), ("csr_use_imm", 1), ("csr_write", 1),
    ("csr_addr", 12), ("rs1", 5), ("rs2", 5), ("rd", 5), ("imm", 32),
]  # fmt: skip
WIDTH = sum(w for _, w in FIELDS)

CLASSES = [
    "illegal", "alu", "branch", "jal", "jalr", "load", "store", "muldiv", "csr", "fence",
    "fence.i", "ecall", "ebreak", "mret", "wfi",
]  # fmt: skip
ALU_OPS = ["add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and"]
BRANCHES = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}
MULDIVS = ["mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
LOADS = {"lb": (0, 0), "lh": (1, 0), "lw": (2, 0), "lbu": (0, 1), "lhu": (1, 1)}
STORES = {"sb": 0, "sh": 1, "sw": 2}
CSRS = {"csrrw": 1, "csrrs": 2, "csrrc": 3}
A_RS1, A_PC, A_ZERO = range(3)
B_RS2, B_IMM, B_FOUR = range(3)


def expected(i: Insn) -> dict[str, int]:
    """The decoded_t fields for a decoded instruction."""
    f = dict.fromkeys((n for n, _ in FIELDS), 0)

    def put(cls: str, **kw) -> dict[str, int]:
        return f | {"cls": CLASSES.index(cls), "rs1": i.rs1, "rs2": i.rs2, "rd": i.rd} | kw

    name = i.name
    if name == "lui":
        return put("alu", alu_a=A_ZERO, alu_b=B_IMM, imm=i.imm)
    if name == "auipc":
        return put("alu", alu_a=A_PC, alu_b=B_IMM, imm=i.imm)
    if name in ("jal", "jalr"):
        return put(name, alu_a=A_PC, alu_b=B_FOUR, imm=i.imm)
    if name in BRANCHES:
        return put("branch", branch_op=BRANCHES[name], imm=i.imm)
    if name in LOADS:
        size, unsigned = LOADS[name]
        return put("load", alu_b=B_IMM, mem_size=size, mem_unsigned=unsigned, imm=i.imm)
    if name in STORES:
        return put("store", alu_b=B_IMM, mem_size=STORES[name], imm=i.imm)
    if name in MULDIVS:
        return put("muldiv", muldiv_op=MULDIVS.index(name))
    if name in ALU_OPS:
        return put("alu", alu_op=ALU_OPS.index(name))
    if name.startswith("csrr"):
        use_imm = name.endswith("i")
        return put(
            "csr", csr_op=CSRS[name.removesuffix("i")], csr_use_imm=int(use_imm),
            csr_write=int(i.csr_write), csr_addr=i.csr, imm=i.imm,
        )  # fmt: skip
    if name in CLASSES:
        return put(name)
    base = "sltu" if name == "sltiu" else name.removesuffix("i")
    return put("alu", alu_op=ALU_OPS.index(base), alu_b=B_IMM, imm=i.imm)


def unpack(value: int) -> dict[str, int]:
    fields = {}
    for name, width in reversed(FIELDS):
        fields[name] = value & ((1 << width) - 1)
        value >>= width
    return fields


async def check(dut, word: int) -> str:
    dut.i_insn.value = word
    await Timer(1, "ns")
    insn = decode(word)
    got, want = unpack(int(dut.o_decoded.value)), expected(insn)
    wrong = {n: (got[n], want[n]) for n, _ in FIELDS if got[n] != want[n]}
    assert not wrong, f"insn {word:08x} ({insn.name}): (got, expected) = {wrong}"
    assert int(dut.o_insn.value) == insn_bits(word), f"insn {word:08x}: wrong o_insn"
    return insn.name


@cocotb.test()
async def every_opcode_funct3_funct7(dut):
    """All 2^17 combinations, with random values in the other fields."""
    assert len(dut.o_decoded) == WIDTH
    legal = 0
    for fixed in range(1 << 17):
        opcode, funct3, funct7 = fixed & 0x7F, fixed >> 7 & 7, fixed >> 10
        other = random.getrandbits(32) & 0x01FF_8F80
        legal += await check(dut, funct7 << 25 | funct3 << 12 | opcode | other) != "illegal"
    dut._log.info(f"RESULT {1 << 17} opcode, funct3 and funct7 combinations, {legal} legal")


@cocotb.test()
async def every_instruction_and_near_misses(dut):
    """Each table entry with random operands, and with one fixed bit flipped."""
    seen = set()
    for name, mask, match, _ in TABLE:
        for _ in range(50):
            word = match | random.getrandbits(32) & ~mask
            assert await check(dut, word) == name
            await check(dut, word ^ 1 << random.choice([b for b in range(32) if mask >> b & 1]))
        await check(dut, match)  # every operand field 0
        seen.add(name)
    dut._log.info(f"RESULT {len(seen)} instructions, each with 50 operand sets and near misses")


@cocotb.test()
async def random_words(dut):
    count = 20000
    for _ in range(count):
        await check(dut, random.getrandbits(32))
    dut._log.info(f"RESULT {count} random words")

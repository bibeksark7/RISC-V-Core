"""Line points of rtl/ that no test covers, each with its reason (scripts/code_coverage.py)."""

from typing import NamedTuple


class Reason(NamedTuple):
    text: str
    # Bins of the functional coverage (goals.py) that are only hit if the line runs.
    bins: tuple[str, ...] = ()


NO_POINTS = {
    "common/core_pkg.sv": "Only types and constants.",
    "soc/soc_top.sv": "Only instances and wires.",
}

# tb/cov/tests/test_verilator_return.py shows this with a small module.
RETURN = (
    "Not measurable: Verilator counts a case item behind its last statement, and a return leaves "
    "the function before that. The line runs."
)

# (file below rtl/, kind of point, text of its line): why nothing covers it.
EXPLAINED = {
    ("common/decoder.sv", "case", line): Reason(
        RETURN, tuple(f"insn.retired.{insn}" for insn in insns.split())
    )
    for line, insns in {
        "3'b000:  return alternate ? ALU_SUB : ALU_ADD;": "add sub addi",
        "3'b001:  return ALU_SLL;": "sll slli",
        "3'b010:  return ALU_SLT;": "slt slti",
        "3'b011:  return ALU_SLTU;": "sltu sltiu",
        "3'b100:  return ALU_XOR;": "xor xori",
        "3'b101:  return alternate ? ALU_SRA : ALU_SRL;": "srl sra srli srai",
        "3'b110:  return ALU_OR;": "or ori",
        "default: return ALU_AND;": "and andi",
    }.items()
}

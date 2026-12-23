"""ALU and branch compare unit tests (verification plan PIPE-7)."""

from unit_util import Block, RtlError, check_error_is_caught, run_block

PKG, ALU_SV, BRANCH_SV = (f"rtl/common/{n}.sv" for n in ("core_pkg", "alu", "branch_compare"))
ALU = Block("alu", (PKG, ALU_SV))
BRANCH = Block("branch_compare", (PKG, BRANCH_SV))

SRA_IS_LOGICAL = RtlError(
    "sra_is_logical", ALU_SV, "$signed(i_a) >>> i_b[4:0]", "i_a >>> i_b[4:0]", "sra "
)
BLT_IS_UNSIGNED = RtlError(
    "blt_is_unsigned", BRANCH_SV, "BR_LT:   o_taken = less;",
    "BR_LT:   o_taken = less_unsigned;", "blt "
)  # fmt: skip


def test_alu():
    assert run_block(ALU, "cocotb_alu") == 1


def test_branch_compare():
    # Importing the shared operand list also imports the ALU test, which does
    # not apply to this module.
    assert run_block(BRANCH, "cocotb_branch_compare", "branch_compare_matches") == 1


def test_deliberate_alu_error_is_caught():
    check_error_is_caught(ALU, SRA_IS_LOGICAL, "cocotb_alu")


def test_deliberate_branch_error_is_caught():
    check_error_is_caught(BRANCH, BLT_IS_UNSIGNED, "cocotb_branch_compare")

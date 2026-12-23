"""Register file unit test (verification plan PIPE-10)."""

import pytest
from unit_util import Block, RtlError, check_error_is_caught, run_block

RTL = "rtl/inorder/regfile.sv"
REGFILE = Block("regfile", (RTL,))

ERRORS = [
    RtlError(
        "old_value_read_during_write",
        RTL,
        "else if (i_we && i_rd_addr == i_rs2_addr) o_rs2_data = i_rd_data;",
        "",
        "(written in this cycle)",
    ),
    RtlError(
        "x0_shows_the_written_value",
        RTL,
        "if (i_rs1_addr == 5'd0) o_rs1_data = '0;",
        "if (i_rs1_addr == 5'd0) o_rs1_data = i_we && i_rd_addr == 5'd0 ? i_rd_data : '0;",
        "rs1: x0 = ",
    ),
]


def test_regfile():
    assert run_block(REGFILE, "cocotb_regfile") == 1


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(error):
    check_error_is_caught(REGFILE, error, "cocotb_regfile")

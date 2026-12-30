"""Unit test of the output register (verification plan SOC-1)."""

import pytest
from unit_util import Block, RtlError, check_error_is_caught, run_block

RTL = "rtl/soc/board_output.sv"
OUTPUT = Block("board_output", (RTL,))

ERRORS = [
    RtlError(
        "wrong_byte_enable", RTL, "if (i_req_wstrb[b])", "if (i_req_wstrb[3-b])", "AssertionError"
    ),
    RtlError(
        "response_repeated",
        RTL,
        "rsp_valid_q <= i_req_valid;",
        "rsp_valid_q <= i_req_valid || rsp_valid_q && !i_req_we;",
        "response",
    ),
    RtlError(
        "register_at_every_offset",
        RTL,
        "i_req_valid && i_req_addr[11:2] == 10'd0",
        "i_req_valid",
        "AssertionError",
    ),
]


def test_board_output():
    assert run_block(OUTPUT, "cocotb_board_output") == 1


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(error):
    check_error_is_caught(OUTPUT, error, "cocotb_board_output")

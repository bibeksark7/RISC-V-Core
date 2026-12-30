"""Unit test of the UART (verification plan SOC-1)."""

import pytest
from unit_util import Block, RtlError, check_error_is_caught, run_block

RTL = "rtl/soc/uart.sv"
UART = Block("uart", (RTL,), {"DIVISOR": 22})
SHORT = Block("uart", (RTL,), {"DIVISOR": 1})

ERRORS = [
    RtlError("bit_too_short", RTL, "4'd0} - 20'd1;", "4'd0} - 20'd2;", "line is not"),
    RtlError(
        "bit_time_changes_inside_a_byte",
        RTL,
        "count_q      <= bit_cycles_q;",
        "count_q      <= bit_cycles;",
        "line is not",
    ),
    RtlError(
        "divisor_0_is_not_1",
        RTL,
        "divisor_q == 16'd0 ? 16'd1 : divisor_q",
        "divisor_q",
        "line is not",
    ),
    RtlError(
        "wrong_byte_enable",
        RTL,
        "if (i_req_wstrb[3]) lcr_q",
        "if (i_req_wstrb[2]) lcr_q",
        "expected",
    ),
    RtlError(
        "response_repeated",
        RTL,
        "rsp_valid_q <= i_req_valid;",
        "rsp_valid_q <= i_req_valid || (rsp_valid_q && busy_q);",
        "response",
    ),
    RtlError("gap_after_the_stop_bit", RTL, "(!busy_q || byte_done)", "!busy_q", "line is not"),
    RtlError("no_stop_bit", RTL, "bits_left_q  <= 4'd9;", "bits_left_q  <= 4'd8;", "line is not"),
    RtlError(
        "temt_ignores_the_waiting_byte",
        RTL,
        "{!thr_full_q && !busy_q, !thr_full_q}",
        "{!busy_q, !thr_full_q}",
        "expected",
    ),
    RtlError(
        "interrupt_enable_is_divisor",
        RTL,
        "if (i_req_wstrb[1] && dlab)",
        "if (i_req_wstrb[1])",
        "",
    ),
]


@pytest.mark.parametrize("block", [UART, SHORT], ids=lambda b: str(b.parameters["DIVISOR"]))
def test_uart(block):
    assert run_block(block, "cocotb_uart") == 3


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(error):
    check_error_is_caught(UART, error, "cocotb_uart")

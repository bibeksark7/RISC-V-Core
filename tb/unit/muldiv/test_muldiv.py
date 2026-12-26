"""Multiply/divide unit test (verification plan PIPE-8)."""

import pytest
from unit_util import Block, RtlError, check_error_is_caught, run_block

RTL = "rtl/common/muldiv.sv"
SOURCES = ("rtl/common/core_pkg.sv", RTL)
MULDIV = Block("muldiv", SOURCES)
ALTOPS = Block("muldiv", SOURCES, defines=("RISCV_FORMAL_ALTOPS",))

ERRORS = [
    RtlError(
        "mulhsu_b_signed",
        RTL,
        "assign b_signed    = i_op == MD_MULH;",
        "assign b_signed    = i_op == MD_MULH || i_op == MD_MULHSU;",
        "mulhsu ",
    ),
    RtlError(
        "divide_by_zero_negated",
        RTL,
        "(a_negative != b_negative) && i_b != '0;",
        "(a_negative != b_negative);",
        ", 00000000: got 00000001, expected ffffffff",
    ),
    RtlError(
        "flush_misses_divide",
        RTL,
        "if (rst || i_flush) div_busy_q <= 1'b0;",
        "if (rst) div_busy_q <= 1'b0;",
    ),
    RtlError(
        "divide_starts_behind_a_multiply",
        RTL,
        "assign div_ready  = !div_busy_q && mul_valid_q == '0;",
        "assign div_ready  = !div_busy_q;",
        "a result changed or vanished before it was taken",
    ),
]


def test_muldiv():
    assert run_block(MULDIV, "cocotb_muldiv") == 5


def test_muldiv_altops(monkeypatch):
    monkeypatch.setenv("MULDIV_ALTOPS", "1")
    assert run_block(ALTOPS, "cocotb_muldiv") == 5


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(error):
    check_error_is_caught(MULDIV, error, "cocotb_muldiv")

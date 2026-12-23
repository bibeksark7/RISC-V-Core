"""Fetch unit test (verification plan PIPE-11, MEM-1, SVA-4 and MUT-13)."""

from dataclasses import replace

import pytest
from unit_util import Block, RtlError, check_error_is_caught, run_block

RTL = "rtl/inorder/fetch_unit.sv"
SOURCES = ("rtl/common/pma_check.sv", RTL)
SVA = ("tb/sva/fetch_sva.sv", "tb/sva/bind_fetch_unit.sv")
FETCH = Block("fetch_unit", (*SOURCES, *SVA))

ERRORS = [
    # MUT-13, fetch side.
    RtlError(
        "discard_removed",
        RTL,
        "assign rsp_keep   = i_rsp_valid && stale_q == '0;",
        "assign rsp_keep   = i_rsp_valid;",
        "SVA-4: a stale fetch response",
    ),
    RtlError(
        "stalled_request_not_counted_stale",
        RTL,
        "CNT_W'(req_accept && kill_q)",
        "CNT_W'(1'b0)",
        "SVA-4: a stale fetch response",
    ),
    RtlError(
        "stalled_request_replaced",
        RTL,
        "if (o_req_valid && !i_req_ready) begin",
        "if (1'b0) begin",
        "MEM-1: a waiting fetch request was changed",
    ),
    RtlError(
        "limit_ignored",
        RTL,
        "reserved < {1'b0, LIMIT};",
        "reserved <= {1'b0, LIMIT};",
        "MEM-1: too many fetch requests in flight",
    ),
]


def test_fetch_unit():
    assert run_block(FETCH, "cocotb_fetch_unit") == 6


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(error):
    """By the comparison with the model, which sees the error first."""
    model = {
        "discard_removed": "got pc ",
        "stalled_request_not_counted_stale": "got pc ",
        "stalled_request_replaced": "a waiting request changed",
        # The buffer overflows and an instruction is lost.
        "limit_ignored": "got pc ",
    }
    changed = replace(error, message=model[error.name])
    check_error_is_caught(FETCH, changed, "cocotb_fetch_unit")


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_assertion_fires(error, monkeypatch):
    """By the bound assertions, with the comparison turned off."""
    monkeypatch.setenv("FETCH_ASSERTIONS_ONLY", "1")
    check_error_is_caught(FETCH, error, "cocotb_fetch_unit")

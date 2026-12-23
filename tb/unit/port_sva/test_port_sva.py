"""Assertions that no other test makes fail: a response without a request
(verification plan MEM-1), and a redirect to an address that is not a multiple of 4.

A correct memory never gives such a response, and no error in the core can cause
one. The core checks a target before it redirects. So the assertion modules are
simulated on their own, with their inputs driven directly.
"""

import pytest
from unit_util import Block, UnitTestError, run_block

DATA = Block("dmem_sva", ("tb/sva/dmem_sva.sv",))
FETCH = Block("fetch_sva", ("tb/sva/fetch_sva.sv",))
MESSAGES = {
    "dmem_sva": "MEM-1: a data response without a request",
    "fetch_sva": "MEM-1: a fetch response without a request",
}


@pytest.mark.parametrize("block", [DATA, FETCH], ids=lambda b: b.top)
def test_answered_request_is_accepted(block):
    assert run_block(block, "cocotb_port_sva", "answered_request") == 1


@pytest.mark.parametrize("block", [DATA, FETCH], ids=lambda b: b.top)
def test_response_without_request_is_caught(block):
    with pytest.raises(UnitTestError) as e:
        run_block(block, "cocotb_port_sva", "response_without_request")
    assert MESSAGES[block.top] in str(e.value)
    print(f"  {block.top} fires: {MESSAGES[block.top]}")


def test_aligned_redirect_is_accepted():
    assert run_block(FETCH, "cocotb_port_sva", "redirect_to_word") == 1


def test_misaligned_redirect_is_caught():
    message = "fetch_sva: the redirect target is not a multiple of 4"
    with pytest.raises(UnitTestError) as e:
        run_block(FETCH, "cocotb_port_sva", "misaligned_redirect")
    assert message in str(e.value)
    print(f"  fetch_sva fires: {message}")

"""The assertion for a response without a request (verification plan MEM-1).

A correct memory never gives one, and no error in the core can cause one, so the
assertion modules are simulated on their own, with their inputs driven directly.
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

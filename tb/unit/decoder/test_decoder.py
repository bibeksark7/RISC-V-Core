"""Decoder unit test (verification plan PIPE-6)."""

import pytest
from unit_util import Block, RtlError, check_error_is_caught, run_block

RTL = "rtl/common/decoder.sv"
DECODER = Block("decoder", ("rtl/common/core_pkg.sv", RTL))

ERRORS = [
    RtlError(
        "shamt_bit_5_accepted",
        RTL,
        "3'b001:  legal = funct7 == 7'b0000000;",
        "3'b001:  legal = funct7[6:1] == 6'b000000;",
        "(got, expected)",
    ),
    RtlError(
        "csr_set_always_writes",
        RTL,
        "funct3[1:0] == 2'b01 || rs1 != 5'd0",
        "1'b1",
        "'csr_write': (1, 0)",
    ),
]


def test_decoder():
    assert run_block(DECODER, "cocotb_decoder") == 3


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(error):
    check_error_is_caught(DECODER, error, "cocotb_decoder")

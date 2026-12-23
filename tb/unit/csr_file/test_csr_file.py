"""CSR file unit test (verification plan PIPE-9)."""

import pytest
from unit_util import Block, RtlError, check_error_is_caught, run_block

RTL = "rtl/priv/csr_file.sv"
SOURCES = ("rtl/common/core_pkg.sv", RTL)
CSR_FILE = Block("csr_file", SOURCES)

ERRORS = [
    RtlError(
        "mtvec_bit_1_writable",
        RTL,
        "MTVEC_MASK = 32'hFFFF_FFFD;",
        "MTVEC_MASK = 32'hFFFF_FFFF;",
        "wrong o_state_next",
    ),
    RtlError(
        "written_minstret_also_counts",
        RTL,
        "state_d.minstret = {state_q.minstret[63:32], o_csr_wdata};",
        "state_d.minstret = {state_q.minstret[63:32], o_csr_wdata} + 64'(i_retire);",
        "wrong o_state_next",
    ),
    RtlError(
        "read_only_write_accepted",
        RTL,
        "i_query_addr[11:10] == 2'b11);",
        "i_query_addr[11:9] == 3'b110);",
        "f11 write=True: not False",
    ),
]


@pytest.mark.parametrize("parameters", [{}, {"NUM_HPM": 2, "NRET": 2}], ids=["default", "nret2"])
def test_csr_file(parameters):
    assert run_block(Block("csr_file", SOURCES, parameters), "cocotb_csr_file") == 4


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(error):
    check_error_is_caught(CSR_FILE, error, "cocotb_csr_file")

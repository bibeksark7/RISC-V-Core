"""Store and load alignment unit tests (verification plan PIPE-12)."""

from unit_util import Block, RtlError, check_error_is_caught, run_block

STORE_SV, LOAD_SV = "rtl/common/store_align.sv", "rtl/common/load_align.sv"
STORE = Block("store_align", (STORE_SV,))
LOAD = Block("load_align", (LOAD_SV,))

HALF_STROBE_NOT_MOVED = RtlError(
    "half_strobe_not_moved", STORE_SV, "4'b0011 << i_offset", "4'b0011", "store size 1"
)
UNSIGNED_BYTE_IS_SIGNED = RtlError(
    "unsigned_byte_is_signed", LOAD_SV, "data_byte[7] && !i_unsigned", "data_byte[7]", "load size 0"
)


def test_store_align():
    assert run_block(STORE, "cocotb_store_align") == 1


def test_load_align():
    assert run_block(LOAD, "cocotb_load_align") == 1


def test_deliberate_store_error_is_caught():
    check_error_is_caught(STORE, HALF_STROBE_NOT_MOVED, "cocotb_store_align")


def test_deliberate_load_error_is_caught():
    check_error_is_caught(LOAD, UNSIGNED_BYTE_IS_SIGNED, "cocotb_load_align")

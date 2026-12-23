"""PMA check unit test (part of verification plan PIPE-11)."""

import pytest
from unit_util import Block, BuildError, RtlError, build, check_error_is_caught, run_block

RTL = "rtl/common/pma_check.sv"


def table(*regions: tuple[int, int, int]) -> dict[str, object]:
    """Parameters for (base, size, attributes) entries, the first is region 0."""
    n = len(regions)
    bases, sizes, attrs = zip(*reversed(regions), strict=True)
    return {
        "PMA_REGIONS": n,
        "PMA_BASE": f"{32 * n}'h" + "".join(f"{b:08x}" for b in bases),
        "PMA_SIZE": f"{32 * n}'h" + "".join(f"{s:08x}" for s in sizes),
        "PMA_ATTR": f"{4 * n}'h" + "".join(f"{a:x}" for a in attrs),
    }


RAM = (0x8000_0000, 0x0100_0000, 0b0111)
TWO_REGIONS = Block("pma_check", (RTL,), table(RAM, (0xFFFF_0000, 0x0001_0000, 0b1011)))
LAST_BYTES = RtlError(
    "region_one_byte_too_long",
    RTL,
    "i_addr - PMA_BASE[r] < PMA_SIZE[r]",
    "i_addr - PMA_BASE[r] <= PMA_SIZE[r]",
    "81000000: expected 0000",
)


def test_pma_check():
    assert run_block(TWO_REGIONS, "cocotb_pma_check") == 1


def test_deliberate_error_is_caught():
    check_error_is_caught(TWO_REGIONS, LAST_BYTES, "cocotb_pma_check")


@pytest.mark.parametrize(
    ("regions", "message"),
    [
        ([(0x8000_0002, 0x1000, 7)], "not a multiple of ALIGN_BYTES"),
        ([(0x8000_0000, 0x1001, 7)], "not a multiple of ALIGN_BYTES"),
        ([(0x8000_0000, 0, 7)], "empty or extends"),
        ([(0xFFFF_F000, 0x2000, 7)], "empty or extends"),
        ([RAM, (0x80FF_FFFC, 0x1000, 3)], "overlap"),
    ],
)
def test_bad_table_fails_elaboration(regions, message):
    with pytest.raises(BuildError, match=message):
        build(Block("pma_check", (RTL,), table(*regions)))

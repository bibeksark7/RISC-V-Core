"""Test of the board's top level at its pins (verification plan SOC-1)."""

import pytest
import unit_util
from unit_util import ROOT, Block, RtlError, check_error_is_caught, run_block

RTL = "rtl/soc/de10lite_top.sv"
RAM_BYTES = 256
CORE = ("inorder_core", "fetch_unit", "regfile", "rvfi_port")
SOURCES = (
    "rtl/common/core_pkg.sv",
    *(
        str(f.relative_to(ROOT))
        for f in sorted((ROOT / "rtl/common").glob("*.sv"))
        if f.stem != "core_pkg"
    ),
    "rtl/priv/csr_file.sv",
    *(f"rtl/inorder/{name}.sv" for name in CORE),
    *(f"rtl/soc/{name}.sv" for name in ("soc_ram", "uart", "board_output", "soc_top")),
    RTL,
    "tb/models/altpll.sv",
)
BOARD = Block("de10lite_top", SOURCES, {"RAM_BYTES": RAM_BYTES, "RAM_INIT": '"program.hex"'})

# Every digit, and for each LED another sequence of on and off.
OUTPUTS = [0x0F543210, 0x33BA9876, 0x55FEDCBA, 0xFF012345]
BYTE = 0xA6

ERRORS = [
    RtlError(
        "wrong_segment",
        RTL,
        "4'h9:    segments = 7'b1101111;",
        "4'h9:    segments = 7'b1100111;",
        "segments",
    ),
    RtlError(
        "two_digits_swapped",
        RTL,
        "~segments(digits[15:12])",
        "~segments(digits[19:16])",
        "AssertionError",
    ),
    RtlError("leds_rotated", RTL, "{2'b00, leds}", "{2'b00, leds[0], leds[7:1]}", "AssertionError"),
    RtlError(
        "lock_is_ignored",
        RTL,
        "if (!key_q || !locked_q) begin",
        "if (!key_q) begin",
        "after power on",
    ),
    RtlError(
        "button_is_ignored",
        RTL,
        "if (!key_q || !locked_q) begin",
        "if (!locked_q) begin",
        "output during reset",
    ),
    RtlError("reset_is_too_short", RTL, "release_q != 4'd15", "release_q != 4'd1", "cycles after"),
]


def program() -> list[int]:
    """RV32I: x1 = output register, x2 = value, x3 = UART."""

    def lui(rd: int, value: int) -> int:
        return (value + 0x800 & 0xFFFFF000) | rd << 7 | 0x37

    def addi(rd: int, rs1: int, value: int) -> int:
        return (value & 0xFFF) << 20 | rs1 << 15 | rd << 7 | 0x13

    def store(funct3: int, rs1: int, rs2: int) -> int:
        return rs2 << 20 | rs1 << 15 | funct3 << 12 | 0x23

    words = [lui(1, 0x10001000), lui(3, 0x10000000)]
    for value in OUTPUTS:
        words += [lui(2, value), addi(2, 2, value), store(2, 1, 2)]
    return [*words, addi(2, 0, BYTE), store(0, 3, 2), 0x0000006F]  # sb, then a jump to itself


def write_program(block: Block) -> None:
    folder = unit_util.BUILD / block.name()
    folder.mkdir(parents=True, exist_ok=True)
    words = program()
    words += [0] * (RAM_BYTES // 4 - len(words))
    (folder / "program.hex").write_text("".join(f"{word:08x}\n" for word in words))


def test_pins_and_reset():
    write_program(BOARD)
    assert run_block(BOARD, "cocotb_de10lite_top") == 1


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(error):
    write_program(Block(BOARD.top, BOARD.sources, BOARD.parameters, BOARD.defines, error))
    check_error_is_caught(BOARD, error, "cocotb_de10lite_top")

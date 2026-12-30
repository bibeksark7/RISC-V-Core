"""cocotb test for rtl/soc/de10lite_top.sv: pins, display and reset (spec sections 2.5 and 2.6).

A small program writes a few values to the output register, sends one byte and stops. The test sees
only the pins. The model of the PLL has the lock signal after 20 cycles.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge
from test_de10lite_top import BYTE, OUTPUTS

LOCK_CYCLES = 20
RESET_CYCLES = 16
# The lit segments of each digit, a to g, as in the figure of the board's manual.
SEGMENTS = [
    *("abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc"),
    *("abcdefg", "abcdfg", "abcefg", "cdefg", "adef", "bcdeg", "adefg", "aefg"),
]


def digit(pins: int) -> int:
    """The digit on one display, whose segments are on at 0."""
    assert pins >> 7 == 1, "decimal point"
    lit = "".join(name for i, name in enumerate("abcdefg") if not pins >> i & 1)
    assert lit in SEGMENTS, f"segments {lit}"
    return SEGMENTS.index(lit)


def outputs(dut) -> int:
    """The value of the output register, read from the pins."""
    displays = (dut.HEX0, dut.HEX1, dut.HEX2, dut.HEX3, dut.HEX4, dut.HEX5)
    leds = int(dut.LEDR.value)
    assert leds >> 8 == 0, "LEDR8 and LEDR9"
    return leds << 24 | sum(digit(int(h.value)) << 4 * i for i, h in enumerate(displays))


async def run_program(dut) -> int:
    """Watch one run of the program; returns the cycles until its first output."""
    seen, first = [], 0
    bits = []
    for cycle in range(6000):
        await FallingEdge(dut.MAX10_CLK1_50)
        value = outputs(dut)
        if value != (seen[-1] if seen else 0):
            seen.append(value)
            first = first or cycle
        if bits or not int(dut.GPIO.value):
            bits.append(int(dut.GPIO.value))
    assert seen == OUTPUTS, [f"{v:08x}" for v in seen]
    # A start bit, eight data bits and the stop bit, 16 * 22 cycles each.
    middle = [bits[352 * i + 176] for i in range(10)]
    assert middle == [0, *(BYTE >> i & 1 for i in range(8)), 1], "serial output"
    return first


@cocotb.test()
async def pins_and_reset(dut):
    dut.KEY.value = 1
    Clock(dut.MAX10_CLK1_50, 20, unit="ns").start()
    start = await run_program(dut)
    assert start >= LOCK_CYCLES + RESET_CYCLES, f"output {start} cycles after power on"

    # The button is pressed for a while and bounces when it is released.
    for level, cycles in ((0, 100), (1, 5), (0, 3), (1, 12), (0, 1)):
        dut.KEY.value = level
        for cycle in range(cycles):
            await FallingEdge(dut.MAX10_CLK1_50)
            assert (level == 0 and cycle < 8) or outputs(dut) == 0, "output during reset"
    dut.KEY.value = 1
    again = await run_program(dut)
    assert again >= RESET_CYCLES, f"output {again} cycles after the button"

    # In the middle of the byte: the line goes back to 1.
    dut.KEY.value = 0
    for _ in range(8):
        await FallingEdge(dut.MAX10_CLK1_50)
    assert outputs(dut) == 0 and int(dut.GPIO.value) == 1, "output during reset"
    dut._log.info(f"RESULT first output after {start} and {again} cycles")

"""cocotb test for rtl/soc/board_output.sv against a Python integer (SOC-1)."""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge


@cocotb.test()
async def matches_the_model(dut):
    Clock(dut.clk, 10, unit="ns").start()
    writes = 0
    for _ in range(3):  # each round starts with a reset
        dut.rst.value, dut.i_req_valid.value = 1, 0
        await FallingEdge(dut.clk)
        await FallingEdge(dut.clk)
        dut.rst.value = 0
        value, answer = 0, None
        for _ in range(3000):
            assert int(dut.o_rsp_valid.value) == (answer is not None), "response"
            assert int(dut.o_rsp_rdata.value) == (answer or 0), "answer"
            assert int(dut.o_digits.value) == value & 0xFF_FFFF, "digits"
            assert int(dut.o_leds.value) == value >> 24, "LEDs"
            valid, write = random.random() < 0.7, random.random() < 0.5
            word = 4 * random.choice([0, 0, 0, 1, 2, 0x3FF])
            data, strobe = random.getrandbits(32), random.randrange(16)
            dut.i_req_valid.value, dut.i_req_we.value = valid, write
            dut.i_req_addr.value = word + random.randrange(4)
            dut.i_req_wdata.value, dut.i_req_wstrb.value = data, strobe
            answer = (0 if word else value) if valid else None
            if valid and write and word == 0:
                mask = sum(0xFF << 8 * b for b in range(4) if strobe >> b & 1)
                value = value & ~mask | data & mask
                writes += 1
            await FallingEdge(dut.clk)
    assert writes > 500
    dut._log.info(f"RESULT {writes} writes")

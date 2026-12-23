"""cocotb tests that drive smoke_counter. Those named fails_* fail on purpose."""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge


async def reset(dut) -> None:
    Clock(dut.clk, 10, unit="ns").start()
    dut.rst.value = 1
    dut.i_enable.value = 0
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst.value = 0


@cocotb.test()
async def counts_like_the_model(dut):
    """Random enables against a Python model, never enabled at the limit."""
    limit = int(dut.LIMIT.value)
    await reset(dut)
    model = 0
    enables = ""
    for _ in range(200):
        enable = int(random.random() < 0.5 and model != limit)
        if random.random() < 0.05:
            dut.rst.value, model = 1, 0
        else:
            dut.rst.value = 0
            model += enable
        dut.i_enable.value = enable
        enables += str(enable)
        await FallingEdge(dut.clk)
        assert int(dut.o_count.value) == model
    dut._log.info(f"stimulus: {enables}")


@cocotb.test()
async def fails_comparison(dut):
    await reset(dut)
    dut.i_enable.value = 1
    await FallingEdge(dut.clk)
    assert int(dut.o_count.value) == 2, "wrong on purpose"


@cocotb.test()
async def fails_assertion(dut):
    """Every comparison holds; only the assertion in the module fails."""
    limit = int(dut.LIMIT.value)
    await reset(dut)
    dut.i_enable.value = 1
    for i in range(limit + 1):
        assert int(dut.o_count.value) == i
        await FallingEdge(dut.clk)

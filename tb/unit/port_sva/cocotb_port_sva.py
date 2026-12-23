"""Drives the inputs of dmem_sva or fetch_sva (see test_port_sva.py)."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge


async def start(dut):
    """Reset with every input 0; returns the request and response signals."""
    for signal in dut:
        if signal._name.startswith(("i_", "o_")):
            signal.value = 0
    dut.rst.value = 1
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    for _ in range(3):
        await FallingEdge(dut.clk)
    dut.rst.value = 0
    data = dut._name == "dmem_sva"
    names = ("o_dmem_req_valid", "i_dmem_req_ready", "i_dmem_rsp_valid")
    if not data:
        names = ("o_req_valid", "i_req_ready", "i_rsp_valid")
    return [getattr(dut, n) for n in names]


@cocotb.test()
async def answered_request(dut):
    """One request and its response break no rule."""
    valid, ready, response = await start(dut)
    valid.value = ready.value = 1
    await FallingEdge(dut.clk)
    valid.value = 0
    response.value = 1
    await FallingEdge(dut.clk)
    response.value = 0
    for _ in range(3):
        await FallingEdge(dut.clk)


@cocotb.test()
async def response_without_request(dut):
    """The assertion ends the simulation, so this test does not finish."""
    _, _, response = await start(dut)
    response.value = 1
    for _ in range(3):
        await FallingEdge(dut.clk)


async def redirect(dut, target):
    await start(dut)
    dut.i_redirect.value = 1
    dut.i_redirect_pc.value = target
    await FallingEdge(dut.clk)
    dut.i_redirect.value = 0
    for _ in range(3):
        await FallingEdge(dut.clk)


@cocotb.test()
async def redirect_to_word(dut):
    await redirect(dut, 0x80000004)


@cocotb.test()
async def misaligned_redirect(dut):
    """The assertion ends the simulation, so this test does not finish."""
    await redirect(dut, 0x80000006)

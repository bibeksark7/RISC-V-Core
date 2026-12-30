"""cocotb test for rtl/soc/soc_ram.sv against a Python list (SOC-1)."""

import random
from collections import Counter

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

RAM_BASE = 0x8000_0000


async def start(dut):
    Clock(dut.clk, 10, unit="ns").start()
    dut.rst.value = 1
    dut.i_imem_req_valid.value, dut.i_dmem_req_valid.value = 0, 0
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst.value = 0


@cocotb.test()
async def random_requests(dut):
    """Requests on both ports in most cycles. Every answer comes one cycle after its request."""
    await start(dut)
    words = int(dut.RAM_BYTES.value) // 4
    model = [0] * words
    stats: Counter = Counter()
    fetch = data = None  # what the ports must answer now
    for n in range(words + 20000):
        for name, want, valid, got in (
            ("fetch", fetch, dut.o_imem_rsp_valid, dut.o_imem_rsp_data),
            ("data", data, dut.o_dmem_rsp_valid, dut.o_dmem_rsp_rdata),
        ):
            assert int(valid.value) == (want is not None), f"{name} port: response {valid.value}"
            if want is not None and want >= 0:
                assert int(got.value) == want, (
                    f"{name} port: {int(got.value):08x}, expected {want:08x}"
                )
        filling = n < words  # the contents are not defined before the first write
        write = filling or random.random() < 0.5
        word = n if filling else random.randrange(words)
        strobe = 15 if filling else random.randrange(16)
        value = random.getrandbits(32)
        data_valid, fetch_valid = filling or random.random() < 0.8, not filling
        fetch_valid = fetch_valid and random.random() < 0.8
        fetched = word if random.random() < 0.3 else random.randrange(words)

        dut.i_dmem_req_valid.value, dut.i_dmem_req_we.value = data_valid, write
        dut.i_dmem_req_addr.value = RAM_BASE + 4 * word + random.randrange(4)
        dut.i_dmem_req_wdata.value, dut.i_dmem_req_wstrb.value = value, strobe
        dut.i_imem_req_valid.value = fetch_valid
        dut.i_imem_req_addr.value = RAM_BASE + 4 * fetched

        # A fetch in the cycle of a write gets the old word.
        fetch = model[fetched] if fetch_valid else None
        data = None
        if data_valid:
            data = -1 if write else model[word]  # the data of a write's answer has no meaning
        if data_valid and write:
            mask = sum(0xFF << 8 * b for b in range(4) if strobe >> b & 1)
            changed = (model[word] & ~mask | value & mask) != model[word]
            stats["fetches of the word being written"] += (
                fetch_valid and fetched == word and changed
            )
            model[word] = model[word] & ~mask | value & mask
            stats["writes of a part of a word"] += 0 < strobe < 15
        stats["reads"] += data_valid and not write
        stats["fetches"] += fetch_valid
        await FallingEdge(dut.clk)
    assert min(stats.values()) > 500
    dut._log.info("RESULT " + ", ".join(f"{n} {k}" for k, n in stats.items()))


@cocotb.test()
async def reset_keeps_the_contents(dut):
    await start(dut)
    dut.i_dmem_req_valid.value, dut.i_dmem_req_we.value = 1, 1
    dut.i_dmem_req_addr.value = RAM_BASE + 8
    dut.i_dmem_req_wdata.value, dut.i_dmem_req_wstrb.value = 0x1234_5678, 15
    await FallingEdge(dut.clk)
    dut.i_dmem_req_we.value, dut.rst.value = 0, 1
    await FallingEdge(dut.clk)
    assert int(dut.o_dmem_rsp_valid.value) == 0, "response during reset"
    dut.rst.value = 0
    await FallingEdge(dut.clk)
    assert int(dut.o_dmem_rsp_valid.value) == 1
    assert int(dut.o_dmem_rsp_rdata.value) == 0x1234_5678

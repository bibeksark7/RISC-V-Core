"""cocotb test for rtl/inorder/regfile.sv against a Python list (PIPE-10)."""

import random
from collections import Counter

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly


@cocotb.test()
async def random_reads_and_writes(dut):
    Clock(dut.clk, 10, unit="ns").start()
    stats: Counter = Counter()
    for _ in range(3):  # each round starts with a reset, which clears all registers
        dut.rst.value, dut.i_we.value, dut.i_rd_addr.value, dut.i_rd_data.value = 1, 0, 0, 0
        dut.i_rs1_addr.value, dut.i_rs2_addr.value = 0, 0
        await FallingEdge(dut.clk)
        await FallingEdge(dut.clk)
        dut.rst.value = 0
        model = [0] * 32
        for n in range(5000):
            we, rd, data = random.random() < 0.7, random.randrange(32), random.getrandbits(32)
            if n < 32:
                we, rs = False, [n, 31 - n]  # every reset value
            else:
                rs = [rd if random.random() < 0.3 else random.randrange(32) for _ in range(2)]
            dut.i_we.value, dut.i_rd_addr.value, dut.i_rd_data.value = we, rd, data
            dut.i_rs1_addr.value, dut.i_rs2_addr.value = rs
            await ReadOnly()
            if we and rd:
                model[rd] = data
            got = [int(dut.o_rs1_data.value), int(dut.o_rs2_data.value)]
            for port, (addr, value) in enumerate(zip(rs, got, strict=True), start=1):
                same = we and rd == addr
                assert value == model[addr], (
                    f"rs{port}: x{addr} = {value:08x}, expected {model[addr]:08x}"
                    f"{' (written in this cycle)' if same else ''}"
                )
                stats["reads"] += 1
                stats["reads of the register being written"] += same
                stats["reads of x0 while it is written"] += same and addr == 0
            await FallingEdge(dut.clk)
    assert min(stats.values()) > 50
    dut._log.info("RESULT " + ", ".join(f"{n} {k}" for k, n in stats.items()))

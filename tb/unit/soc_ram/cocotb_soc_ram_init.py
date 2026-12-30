"""cocotb test for the contents that rtl/soc/soc_ram.sv loads from a file (SOC-1)."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge
from test_soc_ram import CONTENTS


@cocotb.test()
async def contents_come_from_the_file(dut):
    Clock(dut.clk, 10, unit="ns").start()
    dut.rst.value = 0
    dut.i_dmem_req_we.value = 0
    dut.i_imem_req_valid.value, dut.i_dmem_req_valid.value = 1, 1
    last = len(CONTENTS) - 1
    for n, word in enumerate(CONTENTS):
        dut.i_imem_req_addr.value = 0x8000_0000 + 4 * n
        dut.i_dmem_req_addr.value = 0x8000_0000 + 4 * (last - n)
        await FallingEdge(dut.clk)
        assert int(dut.o_imem_rsp_data.value) == word, f"word {n}"
        assert int(dut.o_dmem_rsp_rdata.value) == CONTENTS[last - n], f"word {last - n}"

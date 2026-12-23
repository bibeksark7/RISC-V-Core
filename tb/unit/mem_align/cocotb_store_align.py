"""cocotb test for rtl/common/store_align.sv against a byte memory (PIPE-12)."""

import random

import cocotb
from cocotb.triggers import Timer


@cocotb.test()
async def store_align_matches_bytes(dut):
    """A word of memory written through the lanes holds the stored bytes."""
    count = 0
    for size in range(3):
        for offset in range(0, 4, 1 << size):
            for _ in range(200):
                data, before = random.getrandbits(32), random.randbytes(4)
                dut.i_size.value, dut.i_offset.value, dut.i_data.value = size, offset, data
                await Timer(1, "ns")
                lanes = int(dut.o_wdata.value).to_bytes(4, "little")
                strobe = int(dut.o_wstrb.value)
                got = bytes(lanes[i] if strobe >> i & 1 else before[i] for i in range(4))
                want = bytearray(before)
                want[offset : offset + (1 << size)] = data.to_bytes(4, "little")[: 1 << size]
                assert got == want, f"store size {size} offset {offset} data {data:08x}"
                count += 1
    dut._log.info(f"RESULT {count} stores")

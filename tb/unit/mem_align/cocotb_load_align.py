"""cocotb test for rtl/common/load_align.sv against a byte memory (PIPE-12)."""

import random

import cocotb
from cocotb.triggers import Timer


@cocotb.test()
async def load_align_matches_bytes(dut):
    count = 0
    for size in range(3):
        for offset in range(0, 4, 1 << size):
            for unsigned in (0, 1):
                for _ in range(200):
                    word = random.randbytes(4)
                    dut.i_size.value, dut.i_offset.value = size, offset
                    dut.i_unsigned.value = unsigned
                    dut.i_rdata.value = int.from_bytes(word, "little")
                    await Timer(1, "ns")
                    value = int.from_bytes(
                        word[offset : offset + (1 << size)], "little", signed=not unsigned
                    )
                    assert int(dut.o_data.value) == value & 0xFFFF_FFFF, (
                        f"load size {size} offset {offset} unsigned {unsigned} word {word.hex()}"
                    )
                    count += 1
    dut._log.info(f"RESULT {count} loads")

"""cocotb test for rtl/common/pma_check.sv with two regions."""

import random

import cocotb
from cocotb.triggers import Timer

# (base, size, attributes), as in test_pma_check.py. The second one ends at 2^32.
REGIONS = [(0x8000_0000, 0x0100_0000, 0b0111), (0xFFFF_0000, 0x0001_0000, 0b1011)]


@cocotb.test()
async def attributes_of_each_region(dut):
    addresses = {0, 0x7FFF_FFFF, 0xFFFF_FFFF, *(random.getrandbits(32) for _ in range(2000))}
    for base, size, _ in REGIONS:
        for edge in (base, base + size):
            addresses |= {(edge + d) % 2**32 for d in range(-8, 8)}
        addresses |= {base + random.randrange(size) for _ in range(1000)}
    for addr in addresses:
        dut.i_addr.value = addr
        await Timer(1, "ns")
        want = sum(a for base, size, a in REGIONS if base <= addr < base + size)
        assert int(dut.o_attr.value) == want, f"{addr:08x}: expected {want:04b}"
    dut._log.info(f"RESULT {len(addresses)} addresses, including both edges of each region")

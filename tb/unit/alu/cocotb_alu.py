"""cocotb test for rtl/common/alu.sv against the Python model (PIPE-7)."""

import random
from itertools import product

import cocotb
from cocotb.triggers import Timer
from rv32_model import alu

# core_pkg::alu_op_e
OPS = ["add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and"]
# 0, 1, -1, smallest and largest signed, and the shift amounts 31, 32 and 33.
CORNERS = [0, 1, 31, 32, 33, 0x7FFF_FFFF, 0x8000_0000, 0x8000_0001, 0xFFFF_FFFE, 0xFFFF_FFFF]


@cocotb.test()
async def alu_matches_model(dut):
    count = 0
    for code, name in enumerate(OPS):
        pairs = list(product(CORNERS, CORNERS))
        pairs += [(random.getrandbits(32), random.getrandbits(32)) for _ in range(1000)]
        pairs += [(random.getrandbits(32), shamt) for shamt in range(32)]
        dut.i_op.value = code
        for a, b in pairs:
            dut.i_a.value, dut.i_b.value = a, b
            await Timer(1, "ns")
            got, want = int(dut.o_result.value), alu(name, a, b)
            assert got == want, f"{name} {a:08x}, {b:08x}: got {got:08x}, expected {want:08x}"
            count += 1
    dut._log.info(f"RESULT {count} operations on {len(OPS)} ALU functions")

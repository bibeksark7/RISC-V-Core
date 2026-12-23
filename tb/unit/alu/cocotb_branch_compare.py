"""cocotb test for rtl/common/branch_compare.sv against the Python model (PIPE-7)."""

import random
from itertools import product

import cocotb
from cocotb.triggers import Timer
from cocotb_alu import CORNERS
from rv32_model import branch

# core_pkg::branch_op_e; 2 and 3 are not branches.
OPS = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}


@cocotb.test()
async def branch_compare_matches_model(dut):
    count = taken = 0
    for code in range(8):
        pairs = list(product(CORNERS, CORNERS))
        pairs += [(random.getrandbits(32), random.getrandbits(32)) for _ in range(500)]
        # Equal values, and values that differ in one bit.
        for _ in range(200):
            a = random.getrandbits(32)
            pairs += [(a, a), (a, a ^ 1 << random.randrange(32))]
        dut.i_op.value = code
        for a, b in pairs:
            dut.i_a.value, dut.i_b.value = a, b
            await Timer(1, "ns")
            want = code in OPS and branch(OPS[code], a, b)
            assert int(dut.o_taken.value) == want, f"{OPS.get(code, code)} {a:08x}, {b:08x}"
            count, taken = count + 1, taken + want
    dut._log.info(f"RESULT {count} comparisons, {taken} taken")

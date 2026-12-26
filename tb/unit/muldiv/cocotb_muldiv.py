"""cocotb tests for rtl/common/muldiv.sv against the Python model (PIPE-8).

A driver issues operations with random gaps, a monitor takes the results with
random back-pressure and checks each against the oldest expected one, so a
lost, repeated or reordered result is an error as well as a wrong value.
"""

import os
import random
from collections import Counter, deque
from itertools import product

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly
from rv32_model import M32, muldiv

OPS = ["mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
CORNERS = [0, 1, 2, 0x7FFF_FFFF, 0x8000_0000, 0x8000_0001, 0xFFFF_FFFE, 0xFFFF_FFFF]
# riscv-formal's alternative operations: insns/insn_<name>.v.
ALTOPS = {
    "mul": (1, 0x5876063E), "mulh": (1, 0xF6583FB7), "mulhsu": (-1, 0xECFBE137),
    "mulhu": (1, 0x949CE5E8), "div": (-1, 0x7F8529EC), "divu": (-1, 0x10E8FD70),
    "rem": (-1, 0x8DA68FA5), "remu": (-1, 0x3138D0E1),
}  # fmt: skip
TIMEOUT = 200  # cycles without progress; a sanity limit, not a latency


def model(name: str, a: int, b: int) -> int:
    if os.environ.get("MULDIV_ALTOPS"):
        sign, mask = ALTOPS[name]
        return (a + sign * b & M32) ^ mask
    return muldiv(name, a, b)


def random_operand() -> int:
    kind = random.random()
    if kind < 0.3:
        return random.choice(CORNERS)
    if kind < 0.5:  # small magnitudes, so that quotients are large
        return random.getrandbits(random.randint(1, 16)) * random.choice([1, -1]) & M32
    return random.getrandbits(32)


def random_op(muls: float = 0.6) -> tuple[str, int, int]:
    name = random.choice(OPS[:4] if random.random() < muls else OPS[4:])
    return name, random_operand(), random_operand()


class Bench:
    """Drives the unit cycle by cycle. Inputs change after the falling edge;
    the handshakes are sampled just before the next rising edge."""

    def __init__(self, dut):
        self.dut = dut
        self.expected: deque = deque()  # (name, a, b, cycle accepted)
        self.cycle = 0
        self.stats: Counter = Counter()
        self.latency: dict[str, set[int]] = {}
        self.shown = None  # a result shown but not taken

    async def start(self) -> None:
        d = self.dut
        Clock(d.clk, 10, unit="ns").start()
        d.rst.value, d.i_flush.value, d.i_valid.value, d.i_ready.value = 1, 0, 0, 0
        d.i_op.value, d.i_a.value, d.i_b.value = 0, 0, 0
        await FallingEdge(d.clk)
        await FallingEdge(d.clk)
        d.rst.value = 0

    async def step(self, op=None, ready: bool = True, flush: bool = False) -> bool:
        """One cycle. Returns whether op was accepted."""
        d = self.dut
        d.i_valid.value = op is not None
        if op:
            d.i_op.value, d.i_a.value, d.i_b.value = OPS.index(op[0]), op[1], op[2]
        d.i_ready.value, d.i_flush.value = int(ready), int(flush)
        await ReadOnly()
        accepted = op is not None and bool(int(d.o_ready.value)) and not flush
        valid = bool(int(d.o_valid.value))
        result = int(d.o_result.value) if valid else None
        if self.shown is not None:
            assert result == self.shown, "a result changed or vanished before it was taken"
        self.shown = result if valid and not ready and not flush else None
        if valid:
            assert self.expected, "a result without an operation"
        if valid and ready and not flush:
            name, a, b, at = self.expected.popleft()
            want = model(name, a, b)
            assert result == want, f"{name} {a:08x}, {b:08x}: got {result:08x}, expected {want:08x}"
            self.stats[name] += 1
            self.latency.setdefault("multiply" if name[0] == "m" else "divide", set()).add(
                self.cycle - at
            )
        if flush:
            self.stats["flushes"] += 1
            self.stats["flushed operations"] += len(self.expected)
            self.expected.clear()
        if accepted:
            self.expected.append((*op, self.cycle))
        self.cycle += 1
        await FallingEdge(d.clk)
        return accepted

    async def drain(self) -> None:
        for _ in range(TIMEOUT):
            if not self.expected:
                return
            await self.step()
        raise AssertionError(f"no result for {self.expected[0]}")


async def issue_all(b: Bench, ops: list, valid: float, ready: float, flush: float = 0.0) -> None:
    waiting, idle = deque(ops), 0
    presented = None
    while waiting:
        if presented is None and random.random() < valid:
            presented = waiting[0]
        f = random.random() < flush
        accepted = await b.step(presented, random.random() < ready, f)
        if accepted or (f and presented):
            waiting.popleft()  # an operation presented with a flush is dropped
            presented = None
        idle = 0 if accepted or f else idle + 1
        assert idle < TIMEOUT, "no operation accepted"
    await b.drain()


@cocotb.test()
async def corner_operands(dut):
    """Every operation on every pair of corner operands."""
    b = Bench(dut)
    await b.start()
    ops = [(n, x, y) for n in OPS for x, y in product(CORNERS, CORNERS)]
    random.shuffle(ops)
    await issue_all(b, ops, valid=1.0, ready=1.0)
    by_zero = sum(n in OPS[4:] and y == 0 for n, x, y in ops)
    dut._log.info(f"RESULT {len(ops)} corner cases, {by_zero} divisions by zero")
    for kind, cycles in sorted(b.latency.items()):
        dut._log.info(f"RESULT measured latency, {kind}: {sorted(cycles)} cycles")


@cocotb.test()
async def random_operations(dut):
    """Random operands, gaps and back-pressure."""
    b = Bench(dut)
    await b.start()
    for valid, ready in ((1.0, 1.0), (0.3, 1.0), (1.0, 0.3), (0.5, 0.5)):
        await issue_all(b, [random_op() for _ in range(500)], valid, ready)
    dut._log.info("RESULT random operations: " + ", ".join(f"{n} {b.stats[n]}" for n in OPS))


@cocotb.test()
async def multiplies_in_consecutive_cycles(dut):
    """While results are taken at once, a multiply is accepted every cycle."""
    b = Bench(dut)
    await b.start()
    count = 300
    for i in range(count):
        assert await b.step(random_op(muls=1.0)), f"multiply {i} was not accepted at once"
    await b.drain()
    dut._log.info(f"RESULT {count} multiplies accepted in {count} consecutive cycles")


@cocotb.test()
async def flush_drops_operations(dut):
    """Flushes at random times, also in the middle of a divide and together
    with a new operation. Nothing from before a flush may appear after it."""
    b = Bench(dut)
    await b.start()
    await issue_all(b, [random_op(muls=0.5) for _ in range(1500)], 0.7, 0.7, flush=0.05)
    assert b.stats["flushed operations"] > 50
    dut._log.info(
        f"RESULT {b.stats['flushes']} flushes dropped {b.stats['flushed operations']} operations"
    )


@cocotb.test()
async def result_held_for_longer_than_a_divide(dut):
    """The first result waits while a second operation could run to its end behind it.
    Neither may be lost, change, or come out first."""
    b = Bench(dut)
    await b.start()
    pairs = list(product(OPS, OPS))
    for first, second in pairs:
        waiting = [(first, random_operand(), random_operand())]
        waiting += [(second, random_operand(), random_operand())]
        for _ in range(80):  # more than the latencies of both together
            if await b.step(waiting[0] if waiting else None, ready=False):
                waiting.pop(0)
        assert len(waiting) < 2, "no operation accepted"
        await issue_all(b, waiting, valid=1.0, ready=1.0)
    dut._log.info(f"RESULT {len(pairs)} pairs of operations with the first result held back")

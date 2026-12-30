"""cocotb tests for rtl/soc/uart.sv against a Python model and a receiver (SOC-1)."""

import random
from collections import Counter

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge
from uart_model import Request, UartModel

THRE, TEMT = 0x2000, 0x4000  # in the word at offset 4


async def start(dut):
    Clock(dut.clk, 10, unit="ns").start()
    dut.i_req_valid.value, dut.rst.value = 0, 1
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst.value = 0


def drive(dut, request: Request | None):
    dut.i_req_valid.value = request is not None
    if request:
        dut.i_req_we.value, dut.i_req_addr.value = request.write, request.addr
        dut.i_req_wdata.value, dut.i_req_wstrb.value = request.data, request.strobe


def random_request(model: UartModel, quiet: bool, last: Request | None) -> Request | None:
    if quiet and last and last.write:
        return Request(False, 5)  # the status just after a write
    if random.random() < (0.99 if quiet else 0.6):
        return None
    word = random.choices([0, 4, 8, 0xFFC], [10, 4, 1, 1])[0]
    if random.random() < 0.4:
        return Request(False, word + random.randrange(4))
    data, strobe = random.getrandbits(32), random.choice([1, 1, 2, 4, 8, 3, 12, 15])
    if strobe & 8 and random.random() < 0.7:
        data &= 0x7FFF_FFFF  # DLAB is 0 most of the time
    if model.lcr >> 7:
        data = data & ~0xFFFF | random.choice([0, 1, 2, 3])  # short bits
        strobe |= 2
    return Request(True, word, data, strobe)


@cocotb.test()
async def matches_the_model(dut):
    """Registers, answers and the line in every cycle, with random requests."""
    await start(dut)
    stats: Counter = Counter()
    model = UartModel(int(dut.DIVISOR.value))
    request = None
    for n in range(100000):
        # In every second phase there are few requests, so that the sender is often idle.
        request = random_request(model, n // 5000 % 2 == 1, request)
        waiting, line = bool(model.waiting), len(model.line)
        if request and request.write and request.addr == 0 and request.strobe & 1:
            stats["bytes that replace the one that waits"] += waiting and not model.lcr >> 7
        stats["reads while a byte waits and none is sent"] += bool(
            request and not request.write and waiting and not line
        )
        drive(dut, request)
        answer, level = model.step(request)
        stats["bytes that follow without a gap"] += waiting and line == 1
        await FallingEdge(dut.clk)
        assert int(dut.o_rsp_valid.value) == (answer is not None), "response"
        assert int(dut.o_rsp_rdata.value) == (answer or 0), (
            f"answer {int(dut.o_rsp_rdata.value):08x}, expected {answer or 0:08x}"
        )
        assert int(dut.o_tx.value) == level, f"line is not {level} in byte {len(model.sent)}"
    stats["bytes"] = len(model.sent)
    assert min(stats.values()) > 20, stats
    dut._log.info("RESULT " + ", ".join(f"{n} {k}" for k, n in stats.items()))


@cocotb.test()
async def receiver_gets_every_byte(dut):
    """With the divisor after reset and a program that waits for THRE. The receiver only looks at
    the line, and requires every bit to last exactly 16 times the divisor."""
    await start(dut)
    cycles = 16 * int(dut.DIVISOR.value)
    text = bytes(random.randrange(256) for _ in range(12))
    levels: list[int] = []

    async def step(request: Request | None = None) -> int:
        drive(dut, request)
        await FallingEdge(dut.clk)
        levels.append(int(dut.o_tx.value))
        return int(dut.o_rsp_rdata.value)

    for byte in text:
        while not await step(Request(False, 5)) & THRE:
            pass
        await step(Request(True, 0, byte, 1))
    while not await step(Request(False, 5)) & TEMT:
        pass
    first = levels.index(0)
    assert set(levels[:first]) == {1}
    got = []
    for n in range(len(text)):
        frame = levels[first + 10 * n * cycles :][: 10 * cycles]
        bits = [frame[b * cycles : (b + 1) * cycles] for b in range(10)]
        assert all(len(set(b)) == 1 for b in bits), f"byte {n}: a bit has the wrong length"
        assert bits[0][0] == 0 and bits[9][0] == 1, f"byte {n}: no start or stop bit"
        got.append(sum(bits[b + 1][0] << b for b in range(8)))
    assert bytes(got) == text
    assert set(levels[first + 10 * len(text) * cycles :]) <= {1}
    dut._log.info(f"RESULT {len(text)} bytes, {cycles} cycles for each bit")


@cocotb.test()
async def reset_stops_the_byte(dut):
    await start(dut)
    for request in (
        Request(True, 0, 0x8000_0000, 8),  # DLAB
        Request(True, 0, 0x0000_1234, 3),
        Request(True, 0, 0x0000_0000, 8),
        Request(True, 0, 0, 1),
        Request(True, 0, 0, 1),
    ):
        drive(dut, request)
        await FallingEdge(dut.clk)
    drive(dut, None)
    await FallingEdge(dut.clk)
    assert int(dut.o_tx.value) == 0
    dut.rst.value = 1
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    model = UartModel(int(dut.DIVISOR.value))
    for request in (
        Request(False, 0),
        Request(False, 4),
        Request(True, 0, 0x8000_0000, 8),
        Request(False, 0),
        *([None] * 40),
    ):
        drive(dut, request)
        answer, level = model.step(request)
        await FallingEdge(dut.clk)
        assert int(dut.o_rsp_rdata.value) == (answer or 0), "a register has another reset value"
        assert int(dut.o_tx.value) == level == 1, "the line is not idle after reset"

"""cocotb tests for rtl/inorder/fetch_unit.sv (verification plan PIPE-11).

The bench is the instruction memory, decode and the source of redirects. The
data of a word depends on its address, so an instruction from a dropped request
cannot pass for the right one. The model is the program order that spec
section 7.1 requires: after a redirect to T come T, T+4, T+8, ... with their
own data, up to a fault at the first address that is not executable.

With FETCH_ASSERTIONS_ONLY set, the bench does not judge the instructions or
the requests, so that a failure can only come from the bound assertions.

The directed tests set up the exact state in which the redirect arrives and
check it before they continue.
"""

import os
import random
from collections import Counter, deque

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly

RAM, RAM_END = 0x8000_0000, 0x8100_0000
M32 = 0xFFFF_FFFF
LIMIT = 2
JUDGE = not os.environ.get("FETCH_ASSERTIONS_ONLY")
TIMEOUT = 300  # cycles without progress; a sanity limit, not a latency


def word_at(addr: int) -> int:
    return (addr * 0x9E37_79B1 ^ 0x5BD1_E995) & M32


def executable(addr: int) -> bool:
    return RAM <= addr < RAM_END


class Bench:
    def __init__(self, dut):
        self.dut = dut
        self.inflight: deque = deque()  # (address, cycle accepted)
        self.next_pc: int | None = RAM  # next instruction; None after a fault
        self.cycle = 0
        self.taken = 0
        self.waiting = None  # address of a request that was not accepted
        self.held = None  # an instruction shown but not taken
        self.killed = False  # the waiting request is from before a redirect
        self.stats: Counter = Counter()

    async def start(self) -> None:
        d = self.dut
        Clock(d.clk, 10, unit="ns").start()
        d.rst.value, d.i_redirect.value, d.i_redirect_pc.value = 1, 0, 0
        d.i_req_ready.value, d.i_rsp_valid.value, d.i_rsp_data.value = 1, 0, 0
        d.i_ready.value = 1
        await FallingEdge(d.clk)
        await FallingEdge(d.clk)
        assert int(d.o_req_valid.value) == 0, "a request during reset"
        d.rst.value = 0

    async def step(self, mem=True, respond=True, take=True, redirect: int | None = None) -> None:
        """One cycle: the memory accepts a request (mem), answers the oldest
        one (respond), decode takes an instruction (take)."""
        d = self.dut
        respond = respond and bool(self.inflight)
        d.i_req_ready.value, d.i_ready.value, d.i_rsp_valid.value = mem, take, respond
        d.i_rsp_data.value = word_at(self.inflight[0][0]) if respond else random.getrandbits(32)
        d.i_redirect.value = redirect is not None
        d.i_redirect_pc.value = redirect or 0
        await ReadOnly()

        valid, addr = bool(int(d.o_req_valid.value)), int(d.o_req_addr.value)
        if self.waiting is not None and JUDGE:
            assert valid and addr == self.waiting, "a waiting request changed"
        if valid:
            assert executable(addr), f"request for {addr:08x}, which is not executable"
        stalled = valid and not mem
        if redirect is not None:
            self.classify(stalled, respond)

        self.check_output(take, redirect)

        if respond:
            self.inflight.popleft()
        if valid and mem:
            self.inflight.append((addr, self.cycle))
        assert not JUDGE or len(self.inflight) <= LIMIT, "too many requests in flight"
        self.waiting = addr if stalled else None
        self.killed = stalled and (self.killed or redirect is not None)
        if redirect is not None:
            self.next_pc = redirect
        self.cycle += 1
        await FallingEdge(d.clk)

    def classify(self, stalled: bool, respond: bool) -> None:
        s = self.stats
        s["redirects"] += 1
        s[f"{len(self.inflight)} in flight"] += 1
        s["request stalled"] += stalled
        s["stalled with 1 in flight"] += stalled and len(self.inflight) == 1
        s["response in the same cycle"] += respond
        s["earlier target still waiting"] += self.killed
        s["after a fault"] += self.next_pc is None
        s["instruction held"] += self.held is not None

    def check_output(self, take: bool, redirect: int | None) -> None:
        d = self.dut
        valid = bool(int(d.o_valid.value))
        if redirect is not None:
            assert not valid, "an instruction in the cycle of a redirect"
            self.held = None
            return
        if not valid:
            assert self.held is None, "an instruction vanished before it was taken"
            return
        got = tuple(int(s.value) for s in (d.o_pc, d.o_insn, d.o_fault))
        assert self.next_pc is not None, f"{got[0]:08x} after a fault"
        fault = not executable(self.next_pc)
        if not JUDGE:
            got = (self.next_pc, 0 if fault else word_at(self.next_pc), int(fault))
        want = (self.next_pc, 0 if fault else word_at(self.next_pc), int(fault))
        assert got == want, "got pc {:08x} insn {:08x} fault {}, expected {:08x} {:08x} {}".format(
            *got, *want
        )
        self.held = None if take else got
        if take:
            self.taken += 1
            self.stats["faults"] += fault
            self.next_pc = None if fault else (self.next_pc + 4) & M32

    async def expect(self, count: int) -> None:
        """Run at full speed until count more instructions were taken."""
        goal, start = self.taken + count, self.cycle
        while self.taken < goal:
            assert self.cycle - start < TIMEOUT, "no instruction arrives"
            assert self.next_pc is not None, "stopped at a fault before the count was reached"
            await self.step()

    async def fill(self, inflight: int) -> None:
        """Get exactly that many requests in flight, with an empty buffer."""
        for _ in range(TIMEOUT):
            if len(self.inflight) == inflight:
                return
            await self.step(
                mem=len(self.inflight) < inflight, respond=len(self.inflight) > inflight
            )
        raise AssertionError(f"never {inflight} requests in flight")


def target() -> int:
    return RAM + 4 * random.randrange(0x10_0000)


@cocotb.test()
async def sequential_fetch(dut):
    b = Bench(dut)
    await b.start()
    await b.expect(200)
    dut._log.info(f"RESULT 200 instructions in {b.cycle} cycles with a one-cycle memory")


@cocotb.test()
async def redirect_while_a_request_is_stalled(dut):
    """The old request stays on the bus, its response is dropped, and fetch
    continues at the target; also with 1 other request in flight."""
    b = Bench(dut)
    await b.start()
    for inflight in (0, 1):
        for wait_after in (0, 1, 3):
            for same_cycle_response in (False, True):
                await b.expect(5)
                await b.fill(inflight)
                await b.step(mem=False, respond=False)
                assert b.waiting is not None and len(b.inflight) == inflight
                await b.step(mem=False, respond=same_cycle_response, redirect=target())
                assert b.killed
                for _ in range(wait_after):
                    await b.step(mem=False, respond=False)
                await b.expect(5)
    assert b.stats["request stalled"] == 12 and b.stats["stalled with 1 in flight"] == 6
    dut._log.info("RESULT 12 redirects while a request was stalled, 6 of them with 1 in flight")


@cocotb.test()
async def redirect_with_requests_in_flight(dut):
    """1 and 2 requests in flight, answered after, or partly in, the redirect
    cycle, while a further request may be accepted in that cycle."""
    b = Bench(dut)
    await b.start()
    for inflight in (1, 2):
        for respond in (False, True):
            for mem in (False, True):
                for delay in (0, 4):
                    await b.expect(5)
                    await b.fill(inflight)
                    assert len(b.inflight) == inflight
                    await b.step(mem=mem, respond=respond, redirect=target())
                    for _ in range(delay):
                        await b.step(respond=False)
                    await b.expect(5)
    assert b.stats["1 in flight"] == b.stats["2 in flight"] == 8
    dut._log.info("RESULT 8 redirects with 1 request in flight, 8 with 2")


@cocotb.test()
async def second_redirect_before_the_first_one_starts(dut):
    """The last target wins, whether the old request still waits or not."""
    b = Bench(dut)
    await b.start()
    for gap in (0, 2):
        for mem in (False, True):
            await b.expect(5)
            await b.fill(1)
            await b.step(mem=False, respond=False)
            await b.step(mem=False, respond=False, redirect=target())
            for _ in range(gap):
                await b.step(mem=False, respond=False)
            await b.step(mem=mem, respond=False, redirect=target())
            await b.expect(5)
    assert b.stats["earlier target still waiting"] == 4


@cocotb.test()
async def full_buffer_and_faults(dut):
    b = Bench(dut)
    await b.start()
    await b.expect(3)
    for _ in range(10):
        await b.step(take=False)  # decode stalls: the buffer fills, requests stop
    assert b.held and not b.inflight and b.waiting is None
    await b.expect(5)
    # Run off the end of RAM: the instructions before it come first, and the
    # fault is reported once. Then targets that are not executable at all.
    for pc, before in ((RAM_END - 12, 3), (RAM_END, 0), (0, 0), (RAM - 4, 0), (M32 - 3, 0)):
        await b.step(redirect=pc)
        await b.expect(before + 1)
        assert b.next_pc is None
        for _ in range(10):
            await b.step()  # checks that nothing more arrives
    await b.step(redirect=RAM)
    await b.expect(5)
    dut._log.info(f"RESULT {b.stats['faults']} fetch faults reported, each once")


@cocotb.test()
async def random_traffic(dut):
    """Random memory, decode and redirects; every case must occur often."""
    b = Bench(dut)
    await b.start()
    for _ in range(40):
        p_mem, p_rsp, p_take = (random.choice([0.2, 0.5, 0.9, 1.0]) for _ in range(3))
        p_redirect = random.choice([0.02, 0.1, 0.3])
        for _ in range(500):
            redirect = None
            if random.random() < p_redirect:
                redirect = target()
                if random.random() < 0.15:
                    redirect = random.choice([RAM_END - 8, RAM_END - 4, RAM_END, 0])
            await b.step(
                random.random() < p_mem, random.random() < p_rsp, random.random() < p_take, redirect
            )
        await b.step(redirect=target())  # the last target may be close to a fault
        await b.expect(5)
    names = [
        "0 in flight", "1 in flight", "2 in flight", "request stalled", "stalled with 1 in flight",
        "response in the same cycle", "earlier target still waiting", "after a fault",
        "instruction held",
    ]  # fmt: skip
    dut._log.info(f"RESULT {b.taken} instructions, {b.stats['redirects']} redirects")
    dut._log.info("RESULT redirects with " + ", ".join(f"{n}: {b.stats[n]}" for n in names))
    for n in names:
        assert b.stats[n] > 20, f"too few redirects with {n}"

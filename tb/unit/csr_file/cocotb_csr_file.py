"""cocotb tests for rtl/priv/csr_file.sv against the Python model (PIPE-9)."""

import random
from collections import Counter

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly
from csr_model import M32, M64, TABLE, CsrModel, legal

OPS = {"write": 1, "set": 2, "clear": 3}
# core_pkg::csr_state_t, most significant field first: (address, width).
STATE = [(a, 32) for a in (0x300, 0x301, 0x304, 0x305, 0x340, 0x341, 0x342, 0x343, 0x344)]
STATE += [(0xB00, 64), (0xB02, 64)]
PATTERNS = [M32, 0, 0x5555_5555, 0xAAAA_AAAA]


def pack_state(model: CsrModel) -> int:
    value = 0
    for addr, width in STATE:
        value = value << width | (model.counter(addr) if width == 64 else model.values[addr])
    return value


class Bench:
    def __init__(self, dut):
        self.dut = dut
        self.num_hpm = len(dut.i_hpm_event)
        self.max_retire = (1 << len(dut.i_retire)) - 1
        self.model = CsrModel(self.num_hpm)

    async def reset(self) -> None:
        d = self.dut
        d.rst.value = 1
        for s in (
            d.i_query_addr, d.i_query_write, d.i_csr_valid, d.i_csr_op, d.i_csr_write,
            d.i_csr_addr, d.i_csr_operand, d.i_trap_valid, d.i_trap_pc, d.i_trap_cause,
            d.i_trap_tval, d.i_mret, d.i_retire, d.i_hpm_event,
        ):  # fmt: skip
            s.value = 0
        await FallingEdge(d.clk)
        await FallingEdge(d.clk)
        d.rst.value = 0
        self.model = CsrModel(self.num_hpm)

    async def start(self) -> None:
        Clock(self.dut.clk, 10, unit="ns").start()
        await self.reset()

    async def cycle(self, access=None, read=0x300, trap=None, mret=False, retired=0, events=0):
        """One cycle: access is (op, address, operand, write); without one,
        read is the address on the read port. All outputs are compared."""
        d, m = self.dut, self.model
        op, addr, operand, write = access or ("write", read, random.getrandbits(32), False)
        d.i_csr_valid.value = access is not None
        # Without a valid access, a write enable must have no effect.
        d.i_csr_write.value = write if access else random.getrandbits(1)
        d.i_csr_op.value, d.i_csr_addr.value, d.i_csr_operand.value = OPS[op], addr, operand
        d.i_trap_valid.value, d.i_mret.value = trap is not None, mret
        pc, cause, tval = trap or (random.getrandbits(32) for _ in range(3))
        d.i_trap_pc.value, d.i_trap_cause.value, d.i_trap_tval.value = pc, cause, tval
        d.i_retire.value, d.i_hpm_event.value = retired, events
        await ReadOnly()
        where = f"{TABLE[addr][0]}: "
        got = int(d.o_csr_rdata.value)
        assert got == m.values[addr], f"{where}read {got:08x}, expected {m.values[addr]:08x}"
        got, want = int(d.o_csr_wdata.value), m.written_value(op, addr, operand)
        assert got == want, f"{where}{op} gives {got:08x}, expected {want:08x}"
        assert int(d.o_state.value) == pack_state(m), "wrong o_state"
        assert int(d.o_trap_target.value) == m.values[0x305] & ~3, "wrong o_trap_target"
        assert int(d.o_mepc.value) == m.values[0x341], "wrong o_mepc"
        m.step((op, addr, operand) if access and write else None, trap, mret, retired, events)
        assert int(d.o_state_next.value) == pack_state(m), "wrong o_state_next"
        await FallingEdge(d.clk)


@cocotb.test()
async def legality_of_every_address(dut):
    b = Bench(dut)
    await b.start()
    counts = Counter()
    for addr in range(4096):
        for write in (False, True):
            dut.i_query_addr.value, dut.i_query_write.value = addr, write
            await ReadOnly()
            want = legal(addr, write)
            assert int(dut.o_query_legal.value) == want, f"{addr:03x} write={write}: not {want}"
            counts[write] += want
            await FallingEdge(dut.clk)
    dut._log.info(f"RESULT 4096 addresses: {counts[False]} readable, {counts[True]} writable")


@cocotb.test()
async def reset_values_and_write_masks(dut):
    """Reads each CSR after reset, then writes patterns to it and reads back."""
    b = Bench(dut)
    await b.start()
    for addr in TABLE:
        await b.cycle(read=addr)
    for addr in TABLE:
        if not legal(addr, True):
            continue
        for value in [*PATTERNS, *(random.getrandbits(32) for _ in range(4))]:
            for op in OPS:
                await b.cycle((op, addr, value, True))
                await b.cycle(read=addr)
    # Reset clears everything that was written.
    await b.reset()
    for addr in TABLE:
        await b.cycle(read=addr)
    dut._log.info(f"RESULT {len(TABLE)} reset values, 8 patterns for each writable address")


@cocotb.test()
async def counters_carry_into_the_high_half(dut):
    b = Bench(dut)
    await b.start()
    lows = [0xB00, 0xB02, *(0xB03 + i for i in range(b.num_hpm))]
    for high in (0, M32):
        for low in lows:
            await b.cycle(("write", low + 0x80, high, True))
            # Written while the counter's event also happens: no increment.
            events = (1 << b.num_hpm) - 1
            await b.cycle(("write", low, M32 - 1, True), retired=1, events=events)
            assert b.model.counter(low) == high << 32 | M32 - 1
            for _ in range(3):
                await b.cycle(read=low + 0x80, retired=1, events=events)
            assert b.model.counter(low) == ((high << 32 | M32) + 2) & M64
    dut._log.info(f"RESULT {len(lows)} counters carried and wrapped")


@cocotb.test()
async def random_cycles(dut):
    """Random CSR instructions, traps, MRETs, retirement and events."""
    b = Bench(dut)
    await b.start()
    stats = Counter()
    for _ in range(15000):
        kind = random.choices(["csr", "trap", "mret", "none"], [6, 1, 1, 2])[0]
        stats[kind] += 1
        args = {"retired": random.randint(0, b.max_retire if kind != "trap" else 0)}
        args["events"] = random.getrandbits(b.num_hpm)
        if kind == "csr":
            addr = random.choice(list(TABLE))
            if random.random() < 0.5:  # the CSRs that traps change
                addr = random.choice([0x300, 0x305, 0x341, 0x342, 0x343])
            write = legal(addr, True) and random.random() < 0.8
            operand = random.choice([random.getrandbits(32), *PATTERNS]) if write else 0
            op = random.choice(list(OPS) if write else ["set", "clear"])
            args["access"] = (op, addr, operand, write)
        elif kind == "trap":
            args["trap"] = tuple(random.getrandbits(32) for _ in range(3))
        elif kind == "mret":
            args["mret"] = True
        if kind != "csr":
            args["read"] = random.choice(list(TABLE))
        await b.cycle(**args)
    dut._log.info("RESULT random cycles: " + ", ".join(f"{k} {n}" for k, n in stats.items()))

"""Count some of the bins inside the core (tb/cov/inorder_cov.sv) again, from other sources.

The trace does not show the signals of these bins, but it or the harness still knows the
number for some of them, or for a sum of them:

  port.*            the memory models of the harness count requests, stalled cycles, and
                    cycles by the number of requests in flight
  trap_stage.in_wb  the four bins of a cause together are the traps with that cause in the trace
  discard.outstanding
                    the three bins together are the redirects: every taken branch, jump, MRET,
                    FENCE.I, CSR instruction and trap of the trace
  carry.*           the high half of a counter changes between two accesses in the trace by the
                    number of carries, because an access shows all 64 bits

No other source knows the remaining bins: which path an operand took, what an instruction
waited for, what was in the other stages at a trap, and which responses were dropped.

second_counts() returns a range for each sum. It is a single number except at the end of a run,
where up to two instructions have left EX or MEM but are not in the trace, and where the
harness knows only the cycles of the whole run and not those since the last access to mcycle.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from trace_count import BRANCH, CAUSE, CSR, decode, is_taken

NOT_IN_TRACE = 2  # most instructions behind the last packet that can have left EX

IN_FLIGHT = ("none", "one", "two")
WB = ("empty", "load", "store", "other")


@dataclass(frozen=True)
class Sum:
    name: str
    bins: tuple[str, ...]
    low: int
    high: int
    source: str


def port_counts(log: str) -> list[Sum]:
    """The statistics that the harness prints at the end of a run."""
    sums = []
    for port in ("imem", "dmem"):
        found = re.search(
            rf"^harness: {port} requests (\d+), stall cycles (\d+), "
            r"cycles by requests in flight:((?: \d+=\d+)+)$",
            log,
            re.MULTILINE,
        )
        if not found:
            raise ValueError(f"no statistics of the {port} port in the output of the harness")
        cycles = {int(n): int(c) for n, c in (x.split("=") for x in found[3].split())}
        if max(cycles) > 2:
            raise ValueError(f"{max(cycles)} requests in flight on the {port} port")
        counts = {f"port.{port}_in_flight.{n}": cycles.get(i, 0) for i, n in enumerate(IN_FLIGHT)}
        sums += [Sum(name, (name,), n, n, "harness") for name, n in counts.items()]
        for kind, count in (("accepted", int(found[1])), ("stalled", int(found[2]))):
            bins = tuple(f"port.{port}_{kind}.with_{n}" for n in (0, 1))
            sums.append(Sum(f"port.{port}_{kind}", bins, count, count, "harness"))
    return sums


class Counter64:
    """The carries of mcycle or minstret into the high half."""

    def __init__(self) -> None:
        self.value = 0  # after the last access, or after reset
        self.since = 0  # instructions that retired since then
        self.carries = 0

    def access(self, before: int, after: int) -> None:
        # The high half itself can go from its last value to 0.
        self.carries += ((before >> 32) - (self.value >> 32)) % (1 << 32)
        self.value, self.since = after, 0

    def after_end(self, count: int) -> int:
        """All carries, if the counter counted this often after the last access."""
        return self.carries + ((self.value + count) >> 32) - (self.value >> 32)


def trace_counts(lines: Iterable[str], cycles: int) -> list[Sum]:
    traps = dict.fromkeys(CAUSE.values(), 0)
    redirects = 0
    counters = {"mcycle": Counter64(), "minstret": Counter64()}
    for line in lines:
        words = line.split(" ", 9)
        insn = int(words[4][5:], 16)
        name = decode(insn)
        for counter, state in counters.items():
            # rmask/wmask:rdata/wdata; without an access the field is not in the trace.
            found = re.search(rf" csr\.{counter}=\w+/(\w+):(\w+)/(\w+)", line)
            if found:
                wmask, rdata, wdata = (int(v, 16) for v in found.groups())
                state.access(rdata, wdata if wmask else rdata)
                state.since -= wmask != 0 and counter == "minstret"  # replaces its own count
        if words[9].startswith("trap "):
            cause = line.partition(" csr.mcause=")[2].split(" ", 1)[0].rpartition("/")[2]
            traps[CAUSE[int(cause, 16)]] += 1
            redirects += 1
            continue
        for state in counters.values():
            state.since += 1
        if name in BRANCH:
            a, b = (int(w.partition(":")[2], 16) for w in words[6:8])
            redirects += is_taken(name, a, b)
        else:
            redirects += name in CSR or name in ("jal", "jalr", "mret", "fence_i")

    sums = [
        Sum(
            f"trap_stage.in_wb.{cause}",
            tuple(f"trap_stage.in_wb.{cause}.{wb}" for wb in WB),
            n,
            n,
            "trace",
        )
        for cause, n in traps.items()
    ]
    bins = tuple(f"discard.outstanding.{n}" for n in IN_FLIGHT)
    sums.append(Sum("discard.outstanding", bins, redirects, redirects + NOT_IN_TRACE, "trace"))
    for counter, state in counters.items():
        # Every instruction takes at least one cycle.
        most = cycles if counter == "mcycle" else state.since + NOT_IN_TRACE
        low, high = state.after_end(state.since), state.after_end(most)
        name = f"carry.{counter}.carry"
        sums.append(Sum(name, (name,), low, high, "trace"))
    return sums


def second_counts(log: str, trace: Iterable[str]) -> list[Sum]:
    end = re.search(r"^harness: PASS exit code 0 after (\d+) cycles,", log, re.MULTILINE)
    if not end:
        raise ValueError("the run did not pass")
    return port_counts(log) + trace_counts(trace, int(end[1]))


def sum_differences(count: dict[str, int], sums: Iterable[Sum]) -> list[str]:
    errors = []
    for s in sums:
        n = sum(count.get(b, 0) for b in s.bins)
        if not s.low <= n <= s.high:
            wanted = str(s.low) if s.low == s.high else f"{s.low} to {s.high}"
            errors.append(f"{s.name}: {n} in the core, {wanted} from the {s.source}")
    return errors

"""Lockstep co-simulation checker tests on the stub core (verification plan
INF-5 to INF-7).

The co-simulation test program (stub/cosim_prog.S) is turned into a replay
sequence by stub/make_seq.py; the stub core replays it and the harness checks
every packet against Spike.

INF-5: one fault is injected into one RVFI field of one packet
(+stub_inject); the run must stop at that packet with exit status 4, name the
field, and print both traces. The outcome of every injection is written to
build/harness/cosim_injections.txt.
INF-6: the passing run logs exactly the expected overrides; disabling each
rule makes the run stop where the rule is needed; a minstret difference is a
mismatch, never synced. A second program (stub/mcycleh_prog.S) checks S1 where
the high halves of the core's and Spike's mcycle differ.
INF-7: Spike's start state, RAM size and missing devices.
"""

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from harness_util import (
    BUILD,
    COSIM_PROG,
    MAKE_SEQ,
    MCYCLEH_PROG,
    PROFILES,
    STATUS,
    build_elf,
    run,
    vtb,
)

CSRS = ["mstatus", "misa", "mie", "mtvec", "mscratch", "mepc", "mcause", "mtval", "mip"]
CSRS += ["mcycle", "minstret"]
PARTS = ["rmask", "wmask", "rdata", "wdata"]
FIELDS = ["insn", "trap", "rd_addr", "rd_wdata", "pc_rdata", "pc_wdata", "mem_addr"]
FIELDS += ["mem_rmask", "mem_wmask", "mem_rdata", "mem_wdata", "rs1_rdata", "rs2_rdata"]
ALL32 = 0xFFFF_FFFF
ALL64 = (1 << 64) - 1
ECALL, EBREAK = 0x0000_0073, 0x0010_0073
SYNC_LINE = re.compile(r"^harness: SYNC (\d+) ([0-9a-f]{8}) (S\d) (\S+) ([0-9a-f]+) ([0-9a-f]+)$")


def field_code(name: str) -> int:
    """+stub_inject code (stub_core.sv) for "rd_wdata" or "csr.mtvec.wdata"."""
    if name.startswith("csr."):
        _, csr, part = name.split(".")
        return 16 + 4 * CSRS.index(csr) + PARTS.index(part)
    return FIELDS.index(name)


@dataclass
class CosimProgram:
    elf: Path
    seq: Path
    records: list[dict]
    trace: dict[int, list[str]]

    def first(self, pred) -> int:
        return next(r["order"] for r in self.records if pred(r))


def make_seq(elf: Path, out: Path, *extra) -> CosimProgram:
    r = run([sys.executable, "-I", MAKE_SEQ, *extra, elf, out])
    assert r.returncode == 0, r.stderr
    records = json.loads((out / "records.json").read_text())
    trace = {n: (out / f"trace-nret{n}.txt").read_text().splitlines() for n in (1, 2)}
    return CosimProgram(elf, out / "seq.hex", records, trace)


@pytest.fixture(scope="session")
def prog(tmp_path_factory) -> CosimProgram:
    d = tmp_path_factory.mktemp("cosim")
    build_elf(COSIM_PROG, d / "cosim.elf")
    p = make_seq(d / "cosim.elf", d / "seq")
    assert (d / "seq" / "expect.txt").read_text() == "exit 0\nconsole:\ncosim ok\n"
    return p


def run_cosim(p: CosimProgram, nret: int, tmp_path: Path, *extra):
    trace = tmp_path / f"trace-{nret}.txt"
    r = run([vtb(nret), "--trace", trace, *extra, p.elf, f"+stub_seq={p.seq}"])
    return r, (trace.read_text().splitlines() if trace.exists() else [])


def stopped_at(stderr: str) -> int | None:
    m = re.search(r"^harness: MISMATCH at #(\d+) ", stderr, re.M)
    return int(m.group(1)) if m else None


# Record selectors (records.json, written by make_seq.py).
def plain(r):
    """An ALU instruction with a destination register, late in the run (after
    the traps), so that a checker stopping too early cannot pass."""
    return not r["tags"] and r["rd"] != 0 and r["order"] >= 100


def plain_with(reg, zero=False):
    """A plain instruction whose source rs1 or rs2 is x0 (zero) or is not."""
    return lambda r: plain(r) and (r[reg] == 0) == zero


def word(kind):
    return lambda r: kind in r["tags"] and (r["insn"] >> 12) & 7 == 2


def csr(addr, kind):
    return lambda r: f"csr:{addr}" in r["tags"] and kind in r["tags"] and "trap" not in r["tags"]


def trap_on(insn):
    return lambda r: "trap" in r["tags"] and r["insn"] == insn


def fault_load(r):
    return "trap" in r["tags"] and r["insn"] & 0x7F == 0x03


def tagged(tag):
    return lambda r: tag in r["tags"]


# ------------------------------------------------------------------ INF-6


@pytest.mark.parametrize("nret", [1, 2])
@pytest.mark.parametrize("profile", list(PROFILES))
def test_cosim_program_passes(prog, tmp_path, nret, profile):
    r, trace = run_cosim(prog, nret, tmp_path, *PROFILES[profile])
    assert r.returncode == STATUS["pass"], r.stderr
    assert r.stdout == "cosim ok\n"
    assert trace == prog.trace[nret]
    assert f"cosim compared {len(prog.records)} packets" in r.stderr
    assert "MISMATCH" not in r.stderr


def expected_syncs(p: CosimProgram) -> list[tuple[int, str]]:
    """(order, rule) of every override the program needs (spec 11.3)."""
    out = []
    for r in p.records:
        tags, n = r["tags"], r["order"]
        if "trap" in tags:
            continue
        if "csr:b00" in tags or "csr:b80" in tags:
            out.append((n, "S1"))
        hpm = [t for t in tags if t in ("csr:b03", "csr:b83", "csr:323")]
        if hpm and "csr_read" in tags:
            out.append((n, "S2"))
        if "csr:f12" in tags and "csr_read" in tags:
            out.append((n, "S3"))
        if "load_synced" in tags:
            out.append((n, "S4"))
        if "csr:301" in tags and "csr_write" in tags:
            out.append((n, "S6"))
    return out


@pytest.mark.parametrize("nret", [1, 2])
def test_sync_log(prog, tmp_path, nret):
    r, _ = run_cosim(prog, nret, tmp_path)
    assert r.returncode == STATUS["pass"], r.stderr
    syncs = [SYNC_LINE.match(line) for line in r.stderr.splitlines() if " SYNC " in line]
    assert all(syncs), r.stderr
    got = [(int(m.group(1)), m.group(3)) for m in syncs]
    want = expected_syncs(prog)
    assert got == want
    # The program exercises each M1 rule, S1 in all four forms of INF-6.
    rules = [rule for _, rule in want]
    assert rules.count("S1") == 5 and rules.count("S2") == 3
    assert {"S3", "S4", "S6"} <= set(rules)
    counts = " ".join(f"{k}={rules.count(k)}" for k in ("S1", "S2", "S3", "S4", "S6"))
    assert f"sync overrides: {counts}" in r.stderr
    # Each line names the packet's PC and a target.
    pcs = {rec["order"]: rec["pc"] for rec in prog.records}
    for m in syncs:
        assert int(m.group(2), 16) == pcs[int(m.group(1))]
    s3 = next(m for m in syncs if m.group(3) == "S3")
    assert (s3.group(5), s3.group(6)) == ("00000000", "00000005")  # Spike's marchid is 5


@pytest.mark.parametrize("nret", [1, 2])
def test_s1_sets_the_mcycle_high_half(tmp_path, nret):
    """S1 sets all 64 bits of Spike's mcycle, not only the low half: the core's
    counter has crossed a multiple of 2^32 and Spike's has not."""
    build_elf(MCYCLEH_PROG, tmp_path / "mcycleh.elf")
    p = make_seq(tmp_path / "mcycleh.elf", tmp_path / "seq")
    r, trace = run_cosim(p, nret, tmp_path)
    assert r.returncode == STATUS["pass"], r.stderr
    assert trace == p.trace[nret]
    syncs = [SYNC_LINE.match(line) for line in r.stderr.splitlines() if " SYNC " in line]
    assert all(syncs), r.stderr
    assert [(int(m.group(1)), m.group(3)) for m in syncs] == expected_syncs(p)
    # High halves (core, Spike before the override) where they differ.
    high = {int(m.group(1)): (m.group(5)[:8], m.group(6)[:8]) for m in syncs}
    differ = {order: h for order, h in high.items() if h[0] != h[1]}
    assert list(differ.values()) == [("00000001", "00000000"), ("80000000", "7fffffff")]
    # Both are reads of mcycleh, and Spike's rd was compared with the core's.
    for order, (core_high, _) in differ.items():
        assert {"csr:b80", "csr_read"} <= set(p.records[order]["tags"])
        assert f" rd=x{p.records[order]['rd']}:{core_high} " in trace[order]


def rule_needed_at(p: CosimProgram, rule: str) -> int:
    first = p.first(lambda r: (r["order"], rule) in set(expected_syncs(p)))
    # Without S6 Spike keeps misa.M cleared; the next packet reads misa (R1).
    return first + 1 if rule == "S6" else first


@pytest.mark.parametrize("rule", ["S1", "S2", "S3", "S4", "S6"])
def test_each_sync_rule_is_needed(prog, tmp_path, rule):
    r, _ = run_cosim(prog, 1, tmp_path, "--no-sync", rule)
    assert r.returncode == STATUS["mismatch"], r.stderr
    assert stopped_at(r.stderr) == rule_needed_at(prog, rule)
    assert f" {rule} " not in "".join(line for line in r.stderr.splitlines() if " SYNC " in line)


def test_short_encodings_report_16_bits(prog, tmp_path):
    """mtval and rvfi_insn of an illegal 16-bit encoding (spec 1.1). The run
    passes, so Spike reports the same values."""
    r, trace = run_cosim(prog, 1, tmp_path)
    assert r.returncode == STATUS["pass"], r.stderr
    for bits in ("00000001", "00008002", "1234501f"):
        line = next(t for t in trace if f" insn={bits} " in t)
        assert " trap " in line
        assert re.search(rf"csr\.mtval=ffffffff/ffffffff:[0-9a-f]{{8}}/{bits}( |$)", line)


def test_minstret_difference_is_a_mismatch(prog, tmp_path):
    """minstret is compared, never synced (spec 11.4)."""
    at = prog.first(csr("b02", "csr_read"))
    skewed = make_seq(prog.elf, tmp_path / "skew", "--minstret-skew", str(at))
    r, _ = run_cosim(skewed, 1, tmp_path)
    assert r.returncode == STATUS["mismatch"], r.stderr
    assert stopped_at(r.stderr) == at
    assert "csr.minstret.rdata (R2)" in r.stderr
    assert "rd_wdata:" in r.stderr


# ------------------------------------------------------------------ INF-5

# (name, field, packet selector, bits to flip, text that must name the field)
INJECTIONS = [
    ("pc_rdata", "pc_rdata", plain, 0x10, "pc_rdata:"),
    ("insn", "insn", plain, 0x0010_0000, "insn:"),
    ("pc_wdata", "pc_wdata", plain, 0x4, "pc_wdata:"),
    ("trap set", "trap", plain, 1, "trap:"),
    ("trap cleared", "trap", fault_load, 1, "trap:"),
    ("rd_addr", "rd_addr", plain, 1, "rd_addr:"),
    ("rd_wdata", "rd_wdata", plain, 1, "rd_wdata:"),
    ("rs1_rdata", "rs1_rdata", plain_with("rs1"), 1, "rs1_rdata:"),
    ("rs2_rdata", "rs2_rdata", word("store"), 1, "rs2_rdata:"),
    ("rs1_rdata of x0", "rs1_rdata", plain_with("rs1", zero=True), 1, "rs1_rdata:"),
    ("rs2_rdata of x0", "rs2_rdata", plain_with("rs2", zero=True), 1, "rs2_rdata:"),
    ("mem_addr", "mem_addr", word("load"), 0x4, "mem_addr:"),
    ("mem_rmask", "mem_rmask", word("load"), 0x1, "mem_rmask:"),
    ("mem_wmask", "mem_wmask", word("store"), 0x1, "mem_wmask:"),
    ("mem_rdata", "mem_rdata", word("load"), 0x100, "mem_rdata:"),
    ("mem_wdata", "mem_wdata", word("store"), 0x100, "mem_wdata:"),
    ("R1 wrong rdata", "csr.mscratch.rdata", plain, 1, "csr.mscratch.rdata (R1)"),
    ("R1 rmask missing", "csr.mstatus.rmask", plain, ALL32, "csr.mstatus.rmask (R1)"),
    ("R2 wrong minstret", "csr.minstret.rdata", csr("b02", "csr_read"), 1, "(R2)"),
    # S1 copies the wrong mcycle into Spike, so Spike's rd differs.
    ("R2 wrong mcycle", "csr.mcycle.rdata", csr("b00", "csr_read"), 1, "rd_wdata:"),
    (
        "R2 rmask missing",
        "csr.mcycle.rmask",
        csr("b00", "csr_read"),
        ALL64,
        "csr.mcycle.rmask (R2)",
    ),
    ("R2 rmask on other packet", "csr.minstret.rmask", plain, ALL64, "csr.minstret.rmask (R2)"),
    ("W1 wrong wdata", "csr.mscratch.wdata", csr("340", "csr_write"), 1, "csr.mscratch.wdata (W1)"),
    # mtvec bit 1 is hardwired to 0: flipping it gives the legalized value.
    ("W1 legalized wdata", "csr.mtvec.wdata", csr("305", "csr_write"), 2, "csr.mtvec.wdata (W1)"),
    ("W1 wrong wmask", "csr.mscratch.wmask", csr("340", "csr_write"), 0xFFFF_0000, "(W1)"),
    ("W1 counter wmask half", "csr.mcycle.wmask", csr("b00", "csr_write"), ALL64, "(W1)"),
    ("W2 mepc", "csr.mepc.wdata", trap_on(ECALL), 0x4, "csr.mepc.wdata (W2)"),
    ("W2 mcause", "csr.mcause.wdata", trap_on(ECALL), 1, "csr.mcause.wdata (W2)"),
    ("W2 mtval", "csr.mtval.wdata", trap_on(EBREAK), 0x4, "csr.mtval.wdata (W2)"),
    ("W2 mstatus", "csr.mstatus.wdata", trap_on(ECALL), 0x80, "csr.mstatus.wdata (W2)"),
    ("W2 wmask missing", "csr.mcause.wmask", trap_on(ECALL), ALL32, "csr.mcause.wmask (W2)"),
    ("W2 MRET mstatus", "csr.mstatus.wdata", tagged("mret"), 0x8, "csr.mstatus.wdata (W2)"),
    ("W3 minstret increment", "csr.minstret.wmask", plain, 1, "csr.minstret.wmask (W3)"),
    ("W3 mcycle increment", "csr.mcycle.wmask", plain, ALL32, "csr.mcycle.wmask (W3)"),
    ("W3 other CSR", "csr.mepc.wmask", plain, ALL32, "csr.mepc.wmask (W3)"),
    ("S4 load not reported", "mem_rmask", tagged("load_synced"), 0xF, "S4: Spike loaded synced"),
]

_results: list[str] = []


@pytest.fixture(scope="session", autouse=True)
def injection_report():
    """Write the INF-5 results table after the session."""
    yield
    if _results:
        BUILD.mkdir(parents=True, exist_ok=True)
        head = f"{'injection':28} {'field':20} nret  injected  stopped  result"
        (BUILD / "cosim_injections.txt").write_text("\n".join([head, *sorted(_results)]) + "\n")


@pytest.mark.parametrize("nret", [1, 2])
@pytest.mark.parametrize(
    ("name", "field", "select", "xor", "text"), INJECTIONS, ids=[i[0] for i in INJECTIONS]
)
def test_injected_error_is_caught(prog, tmp_path, nret, name, field, select, xor, text):
    at = prog.first(select)
    r, _ = run_cosim(
        prog,
        nret,
        tmp_path,
        f"+stub_inject={field_code(field)}",
        f"+stub_inject_order={at}",
        f"+stub_inject_xor={xor:x}",
    )
    stop = stopped_at(r.stderr)
    ok = (
        r.returncode == STATUS["mismatch"]
        and stop == at
        and text in r.stderr
        and "packets, core:" in r.stderr
        and "packets, spike:" in r.stderr
    )
    _results.append(
        f"{name:28} {field:20} {nret:4}  {at:8}  {stop!s:>7}  {'PASS' if ok else 'FAIL'}"
    )
    assert r.returncode == STATUS["mismatch"], r.stderr
    assert stop == at, r.stderr
    assert text in r.stderr, r.stderr
    # Both traces are printed, ending with the mismatching packet.
    core = r.stderr.split("packets, core:")[1].split("harness: last")[0]
    spike = r.stderr.split("packets, spike:")[1]
    assert f"harness:   #{at} " in core and f"harness:   #{at} " in spike


def test_injection_in_channel_1(prog, tmp_path):
    """With NRET = 2, an error in the younger packet of a pair is reported
    against that packet and channel."""
    at = next(i for i, line in enumerate(prog.trace[2]) if " ch1 " in line and i >= 100)
    r, _ = run_cosim(
        prog,
        2,
        tmp_path,
        f"+stub_inject={field_code('rd_wdata')}",
        f"+stub_inject_order={at}",
        "+stub_inject_xor=1",
    )
    assert r.returncode == STATUS["mismatch"], r.stderr
    assert f"MISMATCH at #{at} ch1 " in r.stderr


def test_every_compared_field_and_rule_is_injected():
    fields = {i[1] for i in INJECTIONS}
    assert set(FIELDS) <= fields
    rules = {i[0].split()[0] for i in INJECTIONS}
    assert {"R1", "R2", "W1", "W2", "W3"} <= rules


# ----------------------------------------------------------------- INF-10


@pytest.mark.parametrize("nret", [1, 2])
@pytest.mark.parametrize("profile", list(PROFILES))
def test_run_ends_after_the_exit_packet(prog, tmp_path, nret, profile):
    """A core that writes a store before it retires it: every packet up to the
    exit store's is still compared."""
    r, trace = run_cosim(prog, nret, tmp_path, *PROFILES[profile], "+stub_late_store")
    assert r.returncode == STATUS["pass"], r.stderr
    assert r.stdout == "cosim ok\n"
    assert trace == prog.trace[nret]
    assert f"cosim compared {len(prog.records)} packets" in r.stderr


@pytest.mark.parametrize("nret", [1, 2])
def test_error_in_the_exit_packet_is_caught(prog, tmp_path, nret):
    last = prog.records[-1]
    assert "store_synced" in last["tags"]
    r, _ = run_cosim(
        prog,
        nret,
        tmp_path,
        "+stub_late_store",
        f"+stub_inject={field_code('mem_wdata')}",
        f"+stub_inject_order={last['order']}",
        "+stub_inject_xor=100",
    )
    assert r.returncode == STATUS["mismatch"], r.stderr
    assert stopped_at(r.stderr) == last["order"]


@pytest.mark.parametrize("nret", [1, 2])
def test_missing_exit_packet_is_an_error(prog, tmp_path, nret):
    r, _ = run_cosim(prog, nret, tmp_path, "+stub_late_store", "+stub_fault=lose_exit")
    assert r.returncode == STATUS["error"], r.stderr
    assert "exit store" in r.stderr and "1000 cycles" in r.stderr


# --------------------------------------------------------- INF-11 and SVA-2


@pytest.mark.parametrize(
    ("flag", "message"),
    [
        ("--pair-traps", "SVA-2: a trap packet is not the youngest in its cycle"),
        ("--pair-serializing", "SVA-2: a serializing instruction does not retire alone"),
    ],
)
def test_grouping_rules_fire(prog, tmp_path, flag, message):
    """Two channel rules that only the assertions check. The packets are
    correct, so without the assertion the run would pass."""
    broken = make_seq(prog.elf, tmp_path / "broken", flag)
    r, _ = run_cosim(broken, 2, tmp_path)
    assert r.returncode == STATUS["assertion"], r.stdout + r.stderr
    assert message in r.stdout
    assert r.stdout.count("SVA-2:") == 1, r.stdout  # no other rule is broken
    assert "harness: ASSERTION failed" in r.stderr
    assert "retired packets:" in r.stderr


@pytest.mark.parametrize("line", ["m-soft", "m-timer", "m-ext", "s-ext"])
def test_interrupt_assertion_fires(prog, tmp_path, line):
    r, _ = run_cosim(prog, 1, tmp_path, "--drive-irq", line)
    assert r.returncode == STATUS["assertion"], r.stdout + r.stderr
    assert "SVA-1: an interrupt input is not 0" in r.stdout


# ------------------------------------------------------------------ INF-7


def test_spike_start_state_and_missing_devices(prog, tmp_path):
    """The first packet matches Spike's reset state; mip reads 0 on Spike; loads
    from the debug module, boot ROM and CLINT addresses and past RAM fault."""
    r, trace = run_cosim(prog, 1, tmp_path)
    assert r.returncode == STATUS["pass"], r.stderr
    assert trace[0].startswith("#0 ch0 pc=80000000 ")
    assert "csr.mstatus=ffffffff/00000000:00001800/00001800" in trace[0]
    assert "csr.misa=ffffffff/00000000:40001100/40001100" in trace[0]
    assert all("csr.mip=ffffffff/00000000:00000000/00000000" in line for line in trace)
    # Four loads trap on the stub (0x0, 0x1000, 0x0200_0000, past RAM); the
    # run passes, so each also faulted on Spike.
    faults = [rec for rec in prog.records if fault_load(rec)]
    assert len(faults) == 4
    assert all("csr.mcause=ffffffff/ffffffff:" in trace[f["order"]] for f in faults)
    assert all(re.search(r"csr\.mcause=\S*/00000005", trace[f["order"]]) for f in faults)


def test_spike_ram_size_follows_the_harness(prog, tmp_path):
    """With 32 MiB of RAM the load past 16 MiB succeeds on Spike, so the stub's
    fault there is a mismatch: Spike's RAM is the harness's, not its default."""
    r, _ = run_cosim(prog, 1, tmp_path, "--ram-bytes", str(32 << 20))
    assert r.returncode == STATUS["mismatch"], r.stderr
    past_ram = [rec for rec in prog.records if fault_load(rec)][-1]
    assert stopped_at(r.stderr) == past_ram["order"]
    assert "trap: core 1 spike 0" in r.stderr


def test_cosim_options_rejected(prog):
    for args in (
        ["--no-sync", "S5"],
        ["--ram-bytes", "8256"],
        ["--num-hpm", "30"],
        ["--drive-irq", "timer"],
    ):
        r = run([vtb(1), *args, prog.elf])
        assert r.returncode == STATUS["error"], args
        assert "harness: ERROR" in r.stderr

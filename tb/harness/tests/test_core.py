"""The in-order core on the harness, in lockstep with Spike (verification plan
ISA-1 to ISA-4, ISA-6, TRAP-1 to TRAP-4, CSR-1, CSR-2, CNT-1 to CNT-3, MEM-1 to
MEM-3, PIPE-1 to PIPE-5, SVA-1, SVA-3 to SVA-5, MUT-13).

The programs are the project's hello-world, the riscv-tests that apply to the
core and the directed programs of sw/directed. The mutant tests run a core with
one deliberate error (mutants.py) and require the expected check to stop it.

Results that a report needs are written to build/harness: core_programs.txt (one
line per run), port_stats.txt (MEM-2) and assertions.txt (what each mutant
triggered).
"""

import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import pytest
from harness_util import BUILD, DIRECTED, PROFILES, ROOT, STATUS, random_state, run
from mutants import MUTANTS, Mutant, build_mutants

sys.path.insert(0, str(ROOT / "tb" / "unit" / "models"))
from csr_model import TABLE

CORE = BUILD / "inorder" / "Vtb"
CORE_NO_RVFI = BUILD / "inorder-norvfi" / "Vtb"
SEEDS = (1, 2, 3)
HELLO = "hello from rv32im\n"
PORT_STATS = re.compile(r"harness: (\w+) requests (\d+), stall cycles (\d+), .* in flight:(.*)")


@pytest.fixture(scope="session")
def elfs(tmp_path_factory) -> dict[str, Path]:
    """hello-world (exit codes 0 and 3), the directed programs, riscv-tests."""
    d = tmp_path_factory.mktemp("programs")
    out = {}
    for code in (0, 3):
        folder = d / f"hello{code}"
        r = run(["make", "-s", "-C", ROOT / "sw/hello", f"BUILD={folder}", f"EXIT_CODE={code}"])
        assert r.returncode == 0, r.stderr
        out[f"hello{code}"] = folder / "hello.elf"
    r = run(["make", "-s", "-C", ROOT / "sw/directed", f"BUILD={d}"])
    assert r.returncode == 0, r.stderr
    out |= {name: d / f"{name}.elf" for name in DIRECTED}
    r = run(["make", "-s", "-C", ROOT / "sw/riscv-tests"])
    assert r.returncode == 0, r.stderr
    out |= {f.stem: f for f in (ROOT / "build/riscv-tests").glob("*.elf")}
    return out


def assert_lockstep_pass(r) -> int:
    """The run passed with every packet compared; returns how many."""
    assert r.returncode == STATUS["pass"], r.stdout + r.stderr
    compared = int(re.search(r"cosim compared (\d+) packets", r.stderr)[1])
    assert compared > 0
    assert f"{compared} instructions retired" in r.stderr
    return compared


# ------------------------------------------------------------- programs


@pytest.mark.parametrize("profile", list(PROFILES))
def test_hello(elfs, profile):
    for seed in SEEDS:
        r = run([CORE, "--seed", seed, *PROFILES[profile], elfs["hello0"]])
        assert_lockstep_pass(r)
        assert r.stdout == HELLO


def test_hello_exit_code_3_is_a_failure(elfs):
    r = run([CORE, elfs["hello3"]])
    assert r.returncode == STATUS["fail"], r.stderr
    assert "FAIL exit code 3" in r.stderr
    assert r.stdout == HELLO


@pytest.fixture(scope="session")
def programs() -> list[str]:
    """Every riscv-test that applies and every directed program, in every delay
    profile, with three seeds: the output of scripts/core_programs.py."""
    r = subprocess.run(
        [sys.executable, ROOT / "scripts/core_programs.py"], capture_output=True, text=True
    )
    (BUILD / "core_programs.txt").write_text(r.stdout)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-6000:]
    return r.stdout.splitlines()


def test_riscv_tests(programs):
    total = "# 63 riscv-tests x 3 profiles x 3 seeds = 567 runs: 567 pass, 0 do not."
    assert sum(line.startswith(total) for line in programs) == 1
    not_run = programs[-1].partition(": ")[2]
    assert not_run == "rv32ui-p-ma_data, rv32mi-p-pmpaddr, rv32mi-p-zicntr"


def test_directed(programs):
    n = len(DIRECTED)
    total = (
        f"# {n} directed programs x 3 profiles x 3 seeds = {9 * n} runs: {9 * n} pass, 0 do not."
    )
    assert sum(line.startswith(total) for line in programs) == 1
    packets, sync = defaultdict(set), defaultdict(set)
    for line in programs:
        name, *fields = line.split()
        if name in DIRECTED:
            packets[name].add(fields[3])
            sync[name] |= {x.split("=")[0] for x in fields[4:] if not x.endswith("=0")}
    # No program depends on timing, except the high-low-high loop of counters.
    assert {name for name, n in packets.items() if len(n) > 1} == {"counters"}
    # Rules S1 to S3 and S6 only where a program accesses those CSRs. S4 never: no
    # program loads an HTIF word.
    assert {name: rules for name, rules in sync.items() if rules} == {
        "counters": {"S1"},
        "csr_reset": {"S1", "S2", "S3"},
        "csr_restart": {"S2"},
        "csr_sweep": {"S1", "S2", "S3", "S6"},
        "hpm_counters": {"S1", "S2"},
    }


# A trace line: PC, next PC, instruction, trap flag, and mcause and mtval after a trap.
PACKET = re.compile(r"#\d+ ch0 pc=(\w+) next=(\w+) insn=(\w+) ")
W2 = r" csr\.{}=\w+/ffffffff:\w+/(\w+)"


def traps(trace: Path) -> list[tuple[int, int, int, int]]:
    """(instruction, mcause, mtval, pc) of every trap packet."""
    out = []
    for line in trace.read_text().splitlines():
        if " trap " in line:
            pc, _, insn = (int(v, 16) for v in PACKET.match(line).groups())
            cause, tval = (int(re.search(W2.format(c), line)[1], 16) for c in ("mcause", "mtval"))
            out.append((insn, cause, tval, pc))
    return out


def test_every_exception_is_covered(elfs, tmp_path):
    """TRAP-1 and TRAP-2: the trace has each cause with each kind of instruction
    that can raise it."""
    trace = tmp_path / "trace.txt"
    assert_lockstep_pass(run([CORE, "--trace", trace, elfs["trap_causes"]]))
    seen = defaultdict(set)
    both = set()  # misaligned and outside RAM at once
    for insn, cause, tval, _ in traps(trace):
        if cause == 2:
            length = 16 if insn & 3 != 3 else 32 if insn & 0x1F != 0x1F else 48
            length = length if insn & 0x3F != 0x3F else 64 if insn & 0x7F != 0x7F else 80
            seen[cause].add((length, insn & 3))
        else:
            seen[cause].add((insn & 0x7F, insn >> 12 & 7 if insn & 0x7F != 0x6F else 0))
        if cause in (0, 4, 6) and not 0x80000000 <= tval < 0x81000000:
            both.add((cause, insn & 0x7F, insn >> 12 & 7))
    assert seen == {
        0: {(0x6F, 0), (0x67, 0)} | {(0x63, f) for f in (0, 1, 4, 5, 6, 7)},
        1: {(0, 0)},  # no instruction was fetched
        2: {(16, 0), (16, 1), (16, 2), (32, 3), (48, 3), (64, 3), (80, 3)},
        3: {(0x73, 0)},
        4: {(0x03, f) for f in (1, 2, 5)},
        5: {(0x03, f) for f in (0, 1, 2, 4, 5)},
        6: {(0x23, f) for f in (1, 2)},
        7: {(0x23, f) for f in (0, 1, 2)},
        11: {(0x73, 0)},
    }
    assert both == {(0, 0x67, 0)} | {(4, 3, f) for f in (1, 2, 5)} | {(6, 0x23, f) for f in (1, 2)}


def test_csr_sweep_is_complete(elfs, tmp_path):
    """CSR-1: every address is read and written, exactly the addresses of spec
    section 4 exist, and each of these is written with at least 16 values by each of
    CSRRW, CSRRS and CSRRC. Lockstep has compared the values."""
    trace = tmp_path / "trace.txt"
    r = run([CORE, "--trace", trace, "--max-cycles", 5000000, elfs["csr_sweep"]])
    assert_lockstep_pass(r)
    read, written = {}, {}  # address: the access is legal
    values = defaultdict(set)  # (address, funct3): operands
    for line in trace.read_text().splitlines():
        insn = int(PACKET.match(line)[3], 16)
        funct3 = insn >> 12 & 7
        if insn & 0x7F != 0x73 or funct3 == 0:
            continue
        address, legal = insn >> 20, " trap " not in line
        writes = funct3 & 3 == 1 or insn >> 15 & 31 != 0
        previous = (written if writes else read).setdefault(address, legal)
        assert previous == legal, hex(address)
        if writes and funct3 < 4:
            values[address, funct3].add(re.search(r" rs1=x\d+:(\w+)", line)[1])
    assert len(read) == len(written) == 4096
    assert {a for a, legal in read.items() if legal} == set(TABLE)
    writable = {a for a in TABLE if a >> 10 != 3}
    assert {a for a, legal in written.items() if legal} == writable
    for address in writable:
        for funct3 in (1, 2, 3):
            got = values[address, funct3]
            assert len(got) >= 16, (hex(address), funct3)
            assert {"ffffffff", "00000000", "55555555", "aaaaaaaa"} <= got


def test_division_corner_cases_are_covered(elfs, tmp_path):
    """The trace shows each operation with each corner case."""
    trace = tmp_path / "trace.txt"
    assert_lockstep_pass(run([CORE, "--trace", trace, elfs["div_corners"]]))
    seen = set()
    packet = re.compile(r" insn=(\w+) .* rs1=x\d+:(\w+) rs2=x\d+:(\w+)")
    for line in trace.read_text().splitlines():
        insn, a, b = (int(v, 16) for v in packet.search(line).groups())
        if insn & 0xFE00007F == 0x02000033 and insn >> 14 & 1:
            op = ("div", "divu", "rem", "remu")[insn >> 12 & 3]
            seen |= {(op, "zero divisor")} if b == 0 else set()
            seen |= {(op, "0 / 0")} if a == b == 0 else set()
            seen |= {(op, "min / -1")} if (a, b) == (0x80000000, 0xFFFFFFFF) else set()
            seen |= {(op, "min / 0")} if (a, b) == (0x80000000, 0) else set()
            seen.add((op, "signs", a >> 31, b >> 31))
            seen |= {(op, "a < b")} if a < b else set()
            seen |= {(op, "a = b")} if a == b else set()
    assert len(seen) == 4 * (4 + 4 + 2), sorted(map(str, seen))


# ------------------------------------------------- MEM-2, back-pressure


def test_port_statistics(elfs):
    """Requests in flight and stalled requests, on each port and profile."""
    rows = [f"{'program':<20}{'profile':<10}{'port':<6}{'requests':<10}{'stalled':<9}in flight"]
    total = {}
    for program in ("rv32ui-p-ld_st", "rv32ui-p-st_ld", "div_corners"):
        for profile, options in PROFILES.items():
            r = run([CORE, *options, elfs[program]])
            assert_lockstep_pass(r)
            ports = PORT_STATS.findall(r.stderr)
            assert [p[0] for p in ports] == ["imem", "dmem"]
            for port, requests, stalled, occupancy in ports:
                rows.append(
                    f"{program:<20}{profile:<10}{port:<6}{requests:<10}{stalled:<9}{occupancy}"
                )
                counts = dict(tuple(map(int, x.split("="))) for x in occupancy.split())
                stalls, cycles = total.setdefault((profile, port), (0, {}))
                for n, c in counts.items():
                    cycles[n] = cycles.get(n, 0) + c
                total[profile, port] = (stalls + int(stalled), cycles)
    (BUILD / "port_stats.txt").write_text("\n".join(rows) + "\n")
    for (profile, port), (stalls, cycles) in total.items():
        if profile == "no-delay":
            assert stalls == 0, port
        else:
            assert stalls > 0, (profile, port)
            assert set(cycles) == {0, 1, 2}, (profile, port, cycles)


# ----------------------------------------------- the build without RVFI


def test_core_without_rvfi(elfs):
    """RVFI_EN = 0: programs run and SVA-3 holds; there is nothing to compare."""
    for profile in PROFILES.values():
        r = run([CORE_NO_RVFI, "--no-cosim", *profile, elfs["hello0"]])
        assert r.returncode == STATUS["pass"], r.stderr
        assert r.stdout == HELLO
        assert " 0 instructions retired" in r.stderr


@pytest.mark.parametrize("options", [[], ["--no-cosim", "--trace", "trace.txt"]])
def test_core_without_rvfi_needs_no_cosim(elfs, options):
    r = run([CORE_NO_RVFI, *options, elfs["hello0"]])
    assert r.returncode == STATUS["error"]
    assert "this build has no RVFI port" in r.stderr


# --------------------------------------- assertions and tests can fail


@pytest.fixture(scope="session")
def mutants() -> dict[str, Mutant]:
    (BUILD / "assertions.txt").write_text("")
    return build_mutants()


def record(line: str) -> None:
    with (BUILD / "assertions.txt").open("a") as f:
        f.write(line + "\n")


@pytest.mark.parametrize("line", ["m-soft", "m-timer", "m-ext", "s-ext"])
def test_interrupt_assertion_fires(elfs, mutants, line):
    r = run([CORE, "--drive-irq", line, elfs["hello0"]])
    assert r.returncode == STATUS["assertion"], r.stderr
    message = "SVA-1: an interrupt input is not 0"
    assert message in r.stdout
    record(f"--drive-irq {line}, hello: status 5, {message}")


# mutant, program, exit status, message. A request error is found by the memory
# model in the same cycle, so the status is the harness's (3), and the assertion
# prints its message (spec 11.5).
CAUGHT = [
    ("discard_removed", "hello0", "assertion", "SVA-4: a stale fetch response reached decode"),
    (
        "fetch_request_withdrawn",
        "hello0",
        "error",
        "MEM-1: a waiting fetch request was changed or withdrawn",
    ),
    (
        "data_request_withdrawn",
        "rv32ui-p-sw",
        "error",
        "MEM-1: a waiting data request was changed or withdrawn",
    ),
    ("data_request_repeated", "rv32ui-p-ld_st", "error", "MEM-1: too many data requests in flight"),
    (
        "store_leaves_before_its_response",
        "rv32ui-p-sw",
        "assertion",
        "SVA-4: a data response does not belong to the instruction in WB",
    ),
    (
        "store_leaves_before_its_response",
        "fence_i",
        "assertion",
        "inorder_sva: FENCE.I did not wait for the data port",
    ),
    (
        "disabled_rvfi_not_zero",
        "hello0",
        "assertion",
        "SVA-3: an RVFI output is not 0 although the port is disabled",
    ),
    (
        "load_use_counted_during_memory_stall",
        "rv32ui-p-ld_st",
        "assertion",
        "inorder_sva: one cycle counts as two kinds of stall",
    ),
    ("fence_i_does_not_restart", "fence_i", "mismatch", "insn: core 00100513 spike 00b00513"),
    ("divide_by_zero_negated", "div_corners", "mismatch", "rd_wdata: core 00000001 spike ffffffff"),
    ("waiting_operand_not_kept", "div_corners", "mismatch", "rs1_rdata: core"),
    ("no_forwarding_mem_rs1", "hazards", "mismatch", "rs1_rdata: core"),
    ("no_forwarding_mem_rs2", "hazards", "mismatch", "rs2_rdata: core"),
    ("no_forwarding_wb_rs1", "hazards", "mismatch", "rs1_rdata: core"),
    ("no_forwarding_wb_rs2", "hazards", "mismatch", "rs2_rdata: core"),
    ("load_data_not_waited_for", "hazards", "mismatch", "rs1_rdata: core"),
    ("load_use_stall_removed", "hpm_counters", "fail", "FAIL exit code 63"),
    ("wrong_path_not_dropped", "branches", "mismatch", "pc_rdata: core"),
    ("muldiv_result_not_waited_for", "hazards", "mismatch", "rd_wdata: core"),
    ("csr_does_not_restart", "csr_restart", "mismatch", "trap: core 1 spike 0"),
    ("mtval_has_all_32_bits", "trap_causes", "mismatch", "csr.mtval.wdata (W2): core ffff0000"),
    (
        "load_fault_before_misaligned",
        "trap_causes",
        "mismatch",
        "csr.mcause.wdata (W2): core 00000005 spike 00000004",
    ),
    (
        "store_fault_before_misaligned",
        "trap_causes",
        "mismatch",
        "csr.mcause.wdata (W2): core 00000007 spike 00000006",
    ),
    ("trap_does_not_drop_ex", "trap_precision", "mismatch", "insn: core 00d42423 spike 02d68f33"),
    (
        "dropped_multiply_keeps_running",
        "trap_precision",
        "assertion",
        "inorder_sva: a cycle without an instruction counts as no stall",
    ),
    ("dropped_multiply_keeps_running", "csr_restart", "mismatch", "rd_wdata: core"),
    (
        "mret_does_not_set_mpie",
        "trap_return",
        "mismatch",
        "csr.mstatus.wdata (W2): core 00001800 spike 00001880",
    ),
    ("extra_csr_addresses", "csr_sweep", "mismatch", "trap: core 0 spike 1"),
    ("mtvec_bit_1_writable", "csr_sweep", "mismatch", "csr.mtvec.rdata (R1): core ffffffff"),
    ("marchid_not_zero", "csr_reset", "fail", "FAIL exit code 28"),
    ("hpm_counters_not_reset", "csr_reset", "fail", "FAIL exit code 103"),
    ("event_id_off_by_one", "csr_reset", "fail", "FAIL exit code 303"),
    ("minstret_counts_traps", "counters", "mismatch", "csr.minstret.rdata (R2): core"),
    ("mcycle_has_no_carry", "counters", "fail", "FAIL exit code 60"),
    ("mcycleh_write_clears_mcycle", "counters", "fail", "FAIL exit code 46"),
    ("hpm_high_half_not_written", "hpm_counters", "fail", "FAIL exit code 23"),
    ("trapping_jump_counted_as_flush", "hpm_counters", "fail", "FAIL exit code 101"),
    ("mret_not_counted", "hpm_counters", "fail", "FAIL exit code 113"),
    ("stall_events_swapped", "hpm_counters", "fail", "FAIL exit code 204"),
    (
        "operand_wait_not_counted",
        "hpm_counters",
        "assertion",
        "inorder_sva: a cycle without an instruction counts as no stall",
    ),
    ("region_one_byte_too_long", "pma_bounds", "error", "dmem: cycle"),
    ("fetch_not_checked", "pma_bounds", "error", "bus error: fetch block at 0x81000000"),
    ("store_not_checked", "pma_bounds", "error", "bus error: access at 0x7ffffffc"),
    ("byte_store_wrong_on_lane_3", "rv32ui-p-sb", "mismatch", "rd_wdata: core"),
]
# The delays that show the error, if not the default ones.
DELAYS = {
    ("store_leaves_before_its_response", "rv32ui-p-sw"): "slow",
    ("store_leaves_before_its_response", "fence_i"): "slow",
    ("dropped_multiply_keeps_running", "csr_restart"): "no-delay",
}


@pytest.mark.parametrize(("name", "program", "status", "message"), CAUGHT)
def test_mutant_is_caught(elfs, mutants, name, program, status, message):
    m = mutants[name]
    options = PROFILES[DELAYS.get((name, program), "default")]
    options = [*options, "--max-cycles", 5000000, *([] if m.rvfi else ["--no-cosim"])]
    r = run([m.vtb, *options, elfs[program], *random_state(1)])
    assert r.returncode == STATUS[status], r.stdout[-2000:] + r.stderr[-4000:]
    out = r.stdout + r.stderr
    assert message in out
    first = next(line for line in out.splitlines() if message in line)
    record(f"mutant {name}, {program}: status {STATUS[status]}, {first.strip()}")


def test_every_mutant_is_tested():
    assert {m.name for m in MUTANTS} == {c[0] for c in CAUGHT}

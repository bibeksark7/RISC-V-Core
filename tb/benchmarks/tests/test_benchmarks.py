"""Tests of scripts/benchmarks.py and of the benchmark programs.

A benchmark result has to be refused when the program computed something wrong, when the
counters it was made from are wrong, and when a run is missing or too short. The first two
are shown on cores with an error, without Spike, so that only the check under test is left.
"""

import re

import benchmarks as bm
import pytest
from benchmarks import Job, Run
from mutants import CSR, Mutant, build_all

WRONG_CORES = {
    # Each of these three changes what one suite computes, but not how it prints.
    "less_is_unsigned": Mutant(
        "less_is_unsigned",
        "common/alu.sv",
        "$signed(i_a) < $signed(i_b)}",
        "i_a < i_b}",
    ),
    "quotient_by_7_is_wrong": Mutant(
        "quotient_by_7_is_wrong",
        "common/muldiv.sv",
        "negate_quotient_q ? -quotient_q : quotient_q;",
        "negate_quotient_q ? -quotient_q : quotient_q + 32'(divisor_q == 32'd7);",
    ),
    "product_is_wrong": Mutant(
        "product_is_wrong",
        "common/muldiv.sv",
        "assign product     = mul_a_q * mul_b_q;",
        "assign product     = mul_a_q * mul_b_q -\n"
        "        (4'(mul_a_q[3:0] * mul_b_q[3:0]) == 4'd9 ? 66'sd4 : 66'sd0);",
    ),
    # Spike gets mcycle from the core, so co-simulation does not notice these two.
    "mcycle_stops_in_stalls": Mutant(
        "mcycle_stops_in_stalls",
        CSR,
        "state_d.mcycle   = state_q.mcycle + 64'd1;",
        "state_d.mcycle   = state_q.mcycle + 64'(!i_hpm_event[2]);",
    ),
    "muldiv_stalls_not_counted": Mutant(
        "muldiv_stalls_not_counted",
        "inorder/inorder_core.sv",
        ".i_hpm_event  (NUM_HPM'(events)),",
        ".i_hpm_event  (NUM_HPM'({events[5:2], 1'b0, events[0]})),",
    ),
}


@pytest.fixture(scope="module")
def cores():
    build_all(WRONG_CORES.values())
    return WRONG_CORES


@pytest.fixture(scope="module")
def good():
    """Correct runs on the core, for the tests that change their output."""
    jobs = [Job("coremark-short", "no-delay", True), Job("dhrystone", "no-delay", True)]
    runs = {job: bm.simulate(job, bm.SPIKE_HARNESS, bm.FAST_HARNESS) for job in jobs}
    assert [run.errors for run in runs.values()] == [[], []]
    return {job.program: (job, run) for job, run in runs.items()}


def errors_after(good, program: str, old: str, new: str) -> list[str]:
    """Errors of a correct run after one change of its output."""
    job, run = good[program]
    assert run.log.count(old) == 1, old
    return bm.check(job, 0, run.log.replace(old, new)).errors


# ------------------------------------------------------------------ errors in the core


@pytest.mark.parametrize(
    ("core", "program", "error"),
    [
        ("less_is_unsigned", "coremark-short", "[0]crcmatrix is not 0x1fd7"),
        ("quotient_by_7_is_wrong", "dhrystone", "Int_2_Loc is"),
        ("product_is_wrong", "matmult-int", "the run ends with FAIL"),
    ],
)
def test_wrong_result_is_found(cores, core, program, error):
    """PERF-1: one program of each suite, checked only by itself."""
    core = cores[core].vtb
    run = bm.simulate(Job(program, "no-delay", False), core, core)
    assert any(error in e for e in run.errors), run.errors


def test_wrong_result_stops_the_report(cores, cli):
    core = cores["quotient_by_7_is_wrong"].vtb
    status, out, _ = cli("dhrystone", "--fast-harness", core)
    assert status == 1
    assert "BAD: dhrystone (default): Int_2_Loc is" in out
    assert "score" not in out


@pytest.mark.parametrize(
    ("core", "error"),
    [
        ("mcycle_stops_in_stalls", "the simulator counted"),
        ("muldiv_stalls_not_counted", "instructions and stalls are"),
    ],
)
def test_wrong_counter_is_found(cores, core, error):
    """PERF-2: in lockstep, which passes."""
    vtb = cores[core].vtb
    run = bm.simulate(Job("dhrystone", "no-delay", True), vtb, vtb)
    assert "harness: PASS" in run.log
    assert any(error in e for e in run.errors), run.errors


# --------------------------------------------------------------- changes of the output


@pytest.mark.parametrize("number", range(22))
def test_every_final_value_of_dhrystone_is_checked(good, number):
    job, run = good["dhrystone"]
    values = list(re.finditer(r"^( *\S+: +)(\S.*)(?=\n +should be)", run.log, re.MULTILINE))
    assert len(values) == 22
    start, end = values[number].span(2)
    changed = run.log[:start] + "7777" + run.log[end:]
    assert len(bm.check(job, 0, changed).errors) == 1


@pytest.mark.parametrize("name", ["seedcrc  ", "[0]crclist", "[0]crcmatrix", "[0]crcstate"])
def test_every_checksum_of_coremark_is_checked(good, name):
    _, run = good["coremark-short"]
    line = next(text for text in run.log.splitlines() if text.startswith(name))
    assert len(errors_after(good, "coremark-short", line, line[:-4] + "0000")) == 1
    assert len(errors_after(good, "coremark-short", line + "\n", "")) == 1


def test_error_message_of_coremark_is_an_error(good):
    message = "[0]ERROR! list crc 0x0000 - should be 0xe714"
    found = errors_after(good, "coremark-short", bm.TOO_SHORT, f"{bm.TOO_SHORT}\n{message}")
    assert found == [message]


def test_long_run_of_coremark_must_be_validated(good):
    """The output of a short run is not good enough for a long one."""
    log = good["coremark-short"][1].log
    found = bm.coremark_errors("coremark-performance", log)
    assert found == ["CoreMark does not say that the operation is validated", bm.TOO_SHORT]


@pytest.mark.parametrize("counter", ["cycles", "instructions"])
@pytest.mark.parametrize("change", [-1000, 1000])
def test_total_that_differs_from_the_simulator(good, counter, change):
    job, run = good["dhrystone"]
    total = re.search(rf"bench: total .*?{counter}=(0x\w+)", run.log)
    changed = f"0x{int(total[1], 16) + change:08x}"
    log = run.log[: total.start(1)] + changed + run.log[total.end(1) :]
    found = bm.check(job, 0, log).errors
    assert len(found) == 1 and "the simulator counted" in found[0]


def test_run_that_was_not_compared(good):
    found = errors_after(good, "dhrystone", "and 0 trap packets", "and 1 trap packets")
    assert found == ["not every instruction was compared with Spike"]


@pytest.mark.parametrize("line", ["bench: timed", "bench: total", "harness: PASS"])
def test_missing_line_is_no_result(good, line):
    assert errors_after(good, "dhrystone", line, "something else") == ["NO RESULT"]


# ------------------------------------------------------------------ several runs


def coremark_run(count: int, per_iteration: int) -> Run:
    return Run(f"Iterations       : {count}\n", [], {"cycles": count * per_iteration}, (200, 170))


def compare(count: int, per_iteration: int) -> list[str]:
    return bm.compare(
        {
            Job("coremark-short", "no-delay", True): coremark_run(10, 450_000),
            Job("coremark-performance", "no-delay", False): coremark_run(count, per_iteration),
        }
    )


def test_long_run_is_long_enough_and_agrees_with_the_short_one():
    assert compare(1112, 450_000) == []
    assert compare(1111, 450_000) == ["coremark-performance takes 10.00 s; raise its iterations"]
    assert compare(1200, 451_000) == [
        "coremark-performance: an iteration takes 1.0022 of that in coremark-short"
    ]


@pytest.mark.parametrize(
    ("behind", "errors"),
    [
        ((203, 172), []),
        ((204, 172), ["mcycle is not equally far behind the simulator: [201, 202, 204]"]),
        ((203, 173), ["minstret is not equally far behind the simulator: [170, 171, 173]"]),
    ],
)
def test_counter_that_falls_behind_in_long_programs(behind, errors):
    runs = {
        Job(program, "no-delay", True): Run("", [], {"cycles": 1}, tail)
        for program, tail in (("ud", (201, 170)), ("st", (202, 171)), ("edn", behind))
    }
    assert bm.compare(runs) == errors


# --------------------------------------------------------------- what the report needs


def test_missing_program_fails(cli, monkeypatch):
    """PERF-3: a program without a result, and one that the suite no longer has."""
    monkeypatch.setattr(bm, "BUILD", bm.BUILD / "empty")
    status, out, _ = cli("statemate")
    assert status == 1
    assert "BAD: statemate (no-delay, lockstep): the run ends with ERROR" in out
    monkeypatch.setattr(bm, "EMBENCH", {"ud": 3999})
    status, _, _ = cli("ud")
    assert status == "benchmarks: Embench has 1 programs, not 19"


def test_lists_of_programs_agree():
    names = bm.output("make", "-s", "-C", bm.PROGRAMS, "list").split()
    assert sorted(names) == sorted(bm.all_programs())
    assert len(bm.job_list(names)) == 2 * 22 + 4


def test_report_is_everything_or_nothing(cli):
    assert cli("--report", "dhrystone")[0] == 2
    assert cli("--report", "--fast-harness", "/bin/true")[0] == 2
    assert cli("no-such-program")[0] == 2


def test_report_refuses_changed_sources(cli, monkeypatch):
    monkeypatch.setattr(bm, "output", lambda *command: " M rtl/common/alu.sv")
    status, out, _ = cli("--report")
    assert "changes that are not committed" in status and out == ""

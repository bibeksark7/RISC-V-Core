"""Tests of scripts/coverage.py: what must make the coverage check fail."""

import re
import shutil
from collections import Counter

import coverage as cov
import pytest
import random_programs as rp
from goals import EXCLUDED, INORDER_BINS, RVFI_BINS
from harness_util import HARNESS_DIR, run
from random_programs import Job
from second_count import NOT_IN_TRACE, Counter64, second_counts
from trace_count import M

GOALS = RVFI_BINS | INORDER_BINS
COMPLETE = Counter({name: int(name not in EXCLUDED) for name in GOALS})


@pytest.fixture(scope="module")
def one_run(built, tmp_path_factory):
    """Counts of one program, its trace and the output of the harness."""
    folder = tmp_path_factory.mktemp("run")
    job = Job("trap", 1, "default")
    elf = rp.compile_program(job, folder)
    options = ("--coverage", folder / "coverage.dat", "--trace", folder / "trace.txt")
    run = rp.simulate(cov.HARNESS, elf, job.seed, job.delays, *options)
    assert run.result == "pass"
    counts = cov.read_coverage((folder / "coverage.dat").read_text())
    return counts, (folder / "trace.txt").read_text().splitlines(), run.log


def test_complete_coverage_passes():
    assert cov.check_goals(COMPLETE, Counter()) == []


def test_empty_bin_fails():
    empty = COMPLETE | Counter()
    empty.update({name: 0 for name in GOALS})
    empty["wait.load_use.rs1"] = 0
    # A hit in a directed program does not replace one in a random program.
    directed = Counter({"wait.load_use.rs1": 5})
    assert cov.check_goals(empty, directed) == ["not hit by the random programs: wait.load_use.rs1"]


@pytest.mark.parametrize("name", EXCLUDED)
def test_excluded_bin_that_is_hit_fails(name):
    hit = COMPLETE + Counter({name: 1})
    hit.update({n: 0 for n in GOALS})
    assert cov.check_goals(hit, Counter()) == [f"excluded, but hit: {name}"]
    assert cov.check_goals(COMPLETE, Counter({name: 1})) == [f"excluded, but hit: {name}"]


def test_wrong_exclusion_fails_on_a_real_run(one_run, monkeypatch):
    monkeypatch.setitem(cov.EXCLUDED, "insn.retired.add", "a wrong reason")
    assert "excluded, but hit: insn.retired.add" in cov.check_goals(one_run[0], Counter())


def test_bins_and_goals_must_be_the_same_set():
    less = Counter({n: c for n, c in COMPLETE.items() if n != "carry.mcycle.carry"})
    assert cov.check_goals(less, Counter()) == ["no bin for the goal carry.mcycle.carry"]
    more = Counter(COMPLETE)
    more["carry.mtime.carry"] = 0
    assert cov.check_goals(more, Counter()) == ["no goal for the bin carry.mtime.carry"]


def test_two_counts_must_match(one_run):
    counts, trace, _ = one_run
    assert cov.differences(counts, cov.count_trace(trace)) == []
    # One packet less in the trace.
    assert cov.differences(counts, cov.count_trace(trace[:-1])) != []
    # A bin that only one side has.
    wrong = cov.count_trace(trace)
    wrong["insn.retired.none"] = 1
    assert cov.differences(counts, wrong) == [
        "insn.retired.none: no such bin in the simulator, 1 in the trace"
    ]


def test_second_count_of_every_sum_must_match(one_run):
    """One more or one less in any bin of any sum is seen, except inside a range."""
    counts, trace, log = one_run
    sums = second_counts(log, trace)
    assert cov.sum_differences(counts, sums) == []
    assert {b for s in sums for b in s.bins} <= INORDER_BINS
    for s in sums:
        assert s.high - s.low <= (NOT_IN_TRACE if s.name == "discard.outstanding" else 1), s
        for name in s.bins:
            for wrong in (s.low - 1, s.high + 1):
                rest = sum(counts[b] for b in s.bins if b != name)
                changed = Counter(counts) | Counter()
                changed[name] = wrong - rest
                errors = cov.sum_differences(changed, sums)
                assert len(errors) == 1 and errors[0].startswith(f"{s.name}: {wrong} in the core")


def test_run_without_port_statistics_has_no_second_count(one_run):
    _, trace, log = one_run
    for port in ("imem", "dmem"):
        with pytest.raises(ValueError, match=f"no statistics of the {port} port"):
            second_counts(log.replace(f"harness: {port} requests", ""), trace)
    with pytest.raises(ValueError, match="did not pass"):
        second_counts(log.replace("PASS exit code 0", ""), trace)


@pytest.mark.parametrize(("before", "after", "carries"), [(9, 9, 0), (9, 10, 1), (2**32 - 1, 0, 1)])
def test_carries_between_two_accesses(before, after, carries):
    counter = Counter64()
    counter.access(0, before << 32 | 5)
    counter.access(after << 32 | 5, 0)
    assert counter.carries == carries


# Errors in the coverage model itself, and the sums that they make wrong.
WRONG_MODELS = {
    # A request must count until the cycle of its response, including that cycle.
    "in_flight_without_the_last_cycle": (
        "u_port.sample(imem_req_valid, imem_req_ready, fetches_q, "
        "dmem_req_valid, dmem_req_ready, accesses_q);",
        "u_port.sample(imem_req_valid, imem_req_ready, fetches_q - 2'(imem_rsp_valid), "
        "dmem_req_valid, dmem_req_ready, accesses_q - 2'(dmem_rsp_valid));",
        {f"port.{p}_in_flight.{n}" for p in ("imem", "dmem") for n in ("none", "one", "two")},
    ),
    "every_increment_is_a_carry": (
        "return before_[31:0] == '1 && now == before_ + 64'd1;",
        "return before_[31:0] == '1 || now == before_ + 64'd1;",
        {"carry.mcycle.carry", "carry.minstret.carry"},
    ),
}


@pytest.fixture(scope="module")
def wrong_models(built):
    """Two builds, one after the other, each with 2 jobs at most."""
    for name, (old, new, _) in WRONG_MODELS.items():
        folder = cov.ROOT / "build" / "random" / "models" / name
        shutil.copytree(cov.ROOT / "tb" / "cov", folder / "cov", dirs_exist_ok=True)
        text = (folder / "cov" / "inorder_cov.sv").read_text()
        assert text.count(old) == 1
        (folder / "cov" / "inorder_cov.sv").write_text(text.replace(old, new))
        command = ["make", "-s", "-C", HARNESS_DIR, "coverage", "JOBS=2", "COPT=-O0"]
        r = run([*command, f"BUILD={folder}", f"COV={folder / 'cov'}"])
        assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("name", WRONG_MODELS)
def test_wrong_coverage_model_is_found(wrong_models, name):
    vtb = cov.ROOT / "build" / "random" / "models" / name / "inorder-cov" / "Vtb"
    result = cov.run_job(vtb, Job("csr", 1, "default"))
    assert result.result == "pass"
    found = {e.split(":")[0] for e in cov.sum_differences(result.simulator, result.sums)}
    assert found == WRONG_MODELS[name][2]


def test_run_that_does_not_pass_fails(cli, monkeypatch):
    monkeypatch.setattr(rp, "MAX_CYCLES", 1000)
    run = cov.run_job(cov.HARNESS, Job("trap", 1, "default"))
    assert run.result.startswith("TIMEOUT")
    assert not run.simulator and not run.trace and not run.sums


def test_feature_turned_off_leaves_its_bins_empty(cli):
    """Without multiply and divide, exactly their bins get no hit at all."""
    kinds = ("muldiv", "muldiv_corner")
    status, out, _ = cli(cov.main, "--sample", 1, "--no-directed", "--without", *kinds)
    assert status == 1
    empty = {m[1] for m in re.finditer(r"^BAD: not hit by the random programs: (\S+)$", out, re.M)}
    ops = "|".join(M)
    own = {
        name
        for name in GOALS
        if re.search(rf"^(insn|operand)\.\w+\.({ops})(\.|$)|\.muldiv$|_busy\.|_running_", name)
    }
    assert len(own) > 150 and own <= empty

    # The same programs with them: these bins are hit, except rare ones.
    status, out, _ = cli(cov.main, "--sample", 1, "--no-directed")
    empty = {m[1] for m in re.finditer(r"^BAD: not hit by the random programs: (\S+)$", out, re.M)}
    assert {f"insn.retired.{op}" for op in M}.isdisjoint(empty)
    assert len(own & empty) < len(own) / 3


def test_report_is_the_whole_measurement(cli):
    assert cli(cov.main, "--report", "--sample", 1)[0] == 2

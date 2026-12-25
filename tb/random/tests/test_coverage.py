"""Tests of scripts/coverage.py: what must make the coverage check fail."""

import re
from collections import Counter

import coverage as cov
import pytest
import random_programs as rp
from goals import EXCLUDED, INORDER_BINS, RVFI_BINS
from random_programs import Job
from trace_count import M

GOALS = RVFI_BINS | INORDER_BINS
COMPLETE = Counter({name: int(name not in EXCLUDED) for name in GOALS})


@pytest.fixture(scope="module")
def one_run(built, tmp_path_factory):
    """Counts of one program, and its trace."""
    folder = tmp_path_factory.mktemp("run")
    job = Job("trap", 1, "default")
    elf = rp.compile_program(job, folder)
    options = ("--coverage", folder / "coverage.dat", "--trace", folder / "trace.txt")
    assert rp.simulate(cov.HARNESS, elf, job.seed, job.delays, *options).result == "pass"
    counts = cov.read_coverage((folder / "coverage.dat").read_text())
    return counts, (folder / "trace.txt").read_text().splitlines()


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
    counts, trace = one_run
    assert cov.differences(counts, cov.count_trace(trace)) == []
    # One packet less in the trace.
    assert cov.differences(counts, cov.count_trace(trace[:-1])) != []
    # A bin that only one side has.
    wrong = cov.count_trace(trace)
    wrong["insn.retired.none"] = 1
    assert cov.differences(counts, wrong) == [
        "insn.retired.none: no such bin in the simulator, 1 in the trace"
    ]


def test_run_that_does_not_pass_fails(cli, monkeypatch):
    monkeypatch.setattr(rp, "MAX_CYCLES", 1000)
    result, simulator, trace = cov.run_job(cov.HARNESS, Job("trap", 1, "default"))
    assert result.startswith("TIMEOUT")
    assert not simulator and not trace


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

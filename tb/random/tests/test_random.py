"""Tests of scripts/random_programs.py and of the generator.

A sweep has to fail for every reason for which its result would be worth nothing, a
failure has to be repeatable from its line, and random programs alone have to find errors
of the core: the mutants here run no directed program.
"""

import pytest
import random_programs as rp
from generate import PROFILES
from mutants import build_mutants
from random_programs import Job, Run

# One mutant for each profile, and how the sweep must report it.
KILLED = {
    "hazard": ("no_forwarding_wb_rs2", "rs2_rdata: core"),
    "branch": ("wrong_path_not_dropped", "pc_rdata: core"),
    "memory": ("byte_store_wrong_on_lane_3", "rd_wdata: core"),
    "trap": ("trap_does_not_drop_ex", "MISMATCH at"),
    "csr": ("mtvec_bit_1_writable", "csr.mtvec."),
    "muldiv": ("muldiv_result_not_waited_for", "rd_wdata: core"),
}


@pytest.fixture(scope="module")
def mutants():
    return build_mutants(name for name, _ in KILLED.values())


@pytest.fixture
def stub(tmp_path):
    """stub(script): a harness that is only this shell script."""

    def make(script: str):
        path = tmp_path / "harness"
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)
        return path

    return make


def summary(packets=100, retired=90, traps=10, end=100) -> str:
    return (
        f"echo 'harness: cosim compared {packets} packets; sync overrides: S1=0'\n"
        f"echo 'harness: cosim compared {retired} retired instructions and {traps} trap packets'\n"
        f"echo 'harness: PASS exit code 0 after 500 cycles, {end} instructions retired'"
    )


# --------------------------------------------------------------- errors in the core


def test_every_profile_has_a_mutant():
    assert KILLED.keys() == PROFILES.keys()


@pytest.mark.parametrize("profile", KILLED)
def test_random_programs_kill_a_mutant(cli, mutants, profile):
    name, message = KILLED[profile]
    status, out, err = cli(rp.main, profile, "--sample", 1, "--harness", mutants[name].vtb)
    assert status == 1
    assert "result=MISMATCH" in out and "BAD: " in out
    assert message in err


def test_failing_seed_replays_to_the_same_failure(cli, mutants):
    """RAND-3."""
    harness = mutants[KILLED["hazard"][0]].vtb
    _, out, _ = cli(rp.main, "hazard", "--sample", 1, "--harness", harness)
    line = next(text for text in out.splitlines() if "result=MISMATCH" in text)
    job = Job(line.split()[0], *next((j.seed, j.delays) for j in jobs_of(line)))
    first = rp.run_job(harness, job).log
    assert "MISMATCH at #" in first
    for _ in range(2):
        status, again, _ = cli(rp.main, "--replay", line, "--harness", harness)
        assert status == 1
        head, _, log = again.partition("\n")
        assert "result=MISMATCH" in head
        assert log == first


def jobs_of(line: str) -> list[Job]:
    """The job of a line, found by its text in the fixed list."""
    jobs = [job for group in rp.read_seeds(rp.SEEDS.read_text()) for job in group]
    found = [job for job in jobs if line.startswith(job.text())]
    assert len(found) == 1
    return found


def test_replay_of_a_good_line(cli):
    _, out, _ = cli(rp.main, "trap", "--sample", 1)
    line = next(text for text in out.splitlines() if "result=pass" in text)
    status, again, _ = cli(rp.main, "--replay", line)
    assert status == 0
    retired = line.split("retired=")[1].split()[0]
    assert f"compared {retired} retired instructions" in again


def test_replay_names_a_version_that_differs(cli):
    line = f"{Job('trap', 1, 'default').text()} {rp.versions()}".replace("gcc=", "gcc=0")
    _, _, err = cli(rp.main, "--replay", line)
    assert "gcc was 0" in err


# ------------------------------------------------------- sweeps that prove nothing


def test_cycle_limit_fails(cli, monkeypatch):
    monkeypatch.setattr(rp, "MAX_CYCLES", 1000)
    status, out, _ = cli(rp.main, "hazard", "--sample", 1)
    assert status == 1
    assert out.count("result=TIMEOUT") == 3 and "BAD: 3 of 3 programs do not pass" in out


def test_hanging_harness_fails(cli, monkeypatch, stub):
    monkeypatch.setattr(rp, "TIMEOUT_S", 0.2)
    status, out, _ = cli(rp.main, "hazard", "--sample", 1, "--harness", stub("exec sleep 5"))
    assert status == 1 and out.count("result=NO-RESULT") == 3


@pytest.mark.parametrize(
    ("script", "result"),
    [
        ("exit 0", "NO RESULT"),
        (
            "echo 'harness: PASS exit code 0 after 500 cycles, 100 instructions retired'",
            "NO RESULT",
        ),
        (summary(packets=99), "NOT COMPARED"),
        (summary(end=101), "NOT COMPARED"),
        (summary(retired=89), "NOT COMPARED"),
        (summary(packets=0, retired=0, traps=0, end=0), "NOT COMPARED"),
        (summary() + "\nexit 1", "FAIL"),
        (summary() + "\nexit 3", "ERROR"),
        (summary() + "\nexit 5", "ASSERTION"),
        (summary() + "\nkill -9 $$", "STATUS -9"),
        (summary(), "pass"),
    ],
)
def test_result_of_a_run(stub, script, result):
    run = rp.simulate(stub(script), rp.SEEDS, 1, "default")
    assert run.result == result
    assert (run.retired, run.traps) == ((90, 10) if result == "pass" else (0, 0))


def test_program_that_does_not_build_fails(monkeypatch):
    monkeypatch.setattr(rp, "LINK", ["--no-such-option"])
    assert rp.run_job(rp.HARNESS, Job("hazard", 1, "default")).result == "NOT BUILT"


def bad(count: dict[str, int], new: int = 0) -> list[str]:
    """Errors for one passing program per profile with these counts, then new seeds."""
    jobs = [Job(profile, 1, "default") for profile in PROFILES]
    runs = [Run("pass", count.get(profile, 2_000_000)) for profile in PROFILES]
    jobs += [Job("hazard", 1_000_000, "default")] * bool(new)
    runs += [Run("pass", new)] * bool(new)
    lines = rp.totals(jobs, runs, len(PROFILES), minimum=True)
    return [line for line in lines if line.startswith("BAD")]


def test_minimum_of_a_profile_and_in_total():
    assert bad({}) == []
    assert bad({"csr": 1_000_000}) == []
    assert bad({"csr": 999_999}) == [
        "BAD: csr has 999999 compared instructions, fewer than 1000000"
    ]
    exact = dict.fromkeys(PROFILES, 1_600_000) | {"hazard": 2_000_000}
    assert bad(exact) == []
    total = "BAD: 9999999 compared instructions in total, fewer than 10000000"
    assert bad(exact | {"hazard": 1_999_999}) == [total]
    # New seeds do not count for the fixed list.
    assert bad(exact | {"hazard": 1_999_999}, new=5_000_000) == [total]


def test_sweep_with_too_few_instructions_fails(cli, tmp_path):
    seeds = tmp_path / "seeds.txt"
    seeds.write_text("".join(f"{profile} 1 default\n" for profile in PROFILES))
    status, out, _ = cli(rp.main, "--seeds", seeds)
    assert status == 1
    assert "total: 6 programs, 6 pass" in out
    assert out.count("fewer than 1000000\n") == 6 and "in total, fewer than 10000000" in out


# ----------------------------------------------------------- lists, generator


@pytest.mark.parametrize(
    "text", ["", "# only a comment", "hazard 1-3 default\nhazard 3 default", "none 1 default"]
)
def test_bad_list_of_seeds(text):
    with pytest.raises(SystemExit):
        rp.read_seeds(text)


def test_new_seeds_are_new():
    fixed = {(j.profile, j.seed) for g in rp.read_seeds(rp.SEEDS.read_text()) for j in g}
    runs = [{(j.profile, j.seed) for j in rp.new_jobs(n, PROFILES)} for n in range(1, 30)]
    assert all(len(seeds) == 15 * len(PROFILES) for seeds in runs)
    assert len(set().union(fixed, *runs)) == len(fixed) + sum(map(len, runs))


@pytest.mark.parametrize("option", ["--sample=1", "--without=alu", "--new-seeds=1", "hazard"])
def test_report_is_the_whole_fixed_list(cli, option):
    assert cli(rp.main, "--report", option)[0] == 2


def test_generator_is_deterministic(tmp_path):
    texts = []
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        rp.compile_program(Job("branch", 7, "default"), tmp_path / name)
        texts.append((tmp_path / name / "program.S").read_text())
    assert texts[0] == texts[1]

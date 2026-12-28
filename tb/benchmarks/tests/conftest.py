"""Fixtures for the tests of the benchmark runner."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import benchmarks as bm
from harness_util import HARNESS_DIR, run


@pytest.fixture(scope="session", autouse=True)
def built():
    """The core with and without its RVFI port, and the programs that the tests run."""
    r = run(["make", "-s", "-C", HARNESS_DIR, bm.SPIKE_HARNESS, bm.FAST_HARNESS, "JOBS=2"])
    assert r.returncode == 0, r.stdout + r.stderr
    programs = "PROGRAMS=coremark-short dhrystone statemate matmult-int"
    r = run(["make", "-s", "-C", bm.PROGRAMS, programs, "JOBS=2"])
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.fixture
def cli(monkeypatch, capfd):
    """cli(*arguments): exit status, standard output, standard error of the runner."""

    def call(*arguments):
        monkeypatch.setattr(sys, "argv", ["benchmarks", *map(str, arguments)])
        try:
            status = bm.main()
        except SystemExit as e:
            status = e.code
        return status, *capfd.readouterr()

    return call

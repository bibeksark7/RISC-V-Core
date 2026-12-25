"""Fixtures shared by the tests of the random programs and of the coverage."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import random_programs as rp
from harness_util import HARNESS_DIR, run


@pytest.fixture(scope="session", autouse=True)
def built():
    """The core without and with coverage (at most 2 jobs)."""
    r = run(["make", "-s", "-C", HARNESS_DIR, rp.HARNESS, "coverage", "JOBS=2"])
    assert r.returncode == 0, r.stdout + r.stderr
    rp.BUILD.mkdir(parents=True, exist_ok=True)


@pytest.fixture
def cli(monkeypatch, capfd):
    """cli(main, *arguments): exit status, standard output, standard error."""

    def call(main, *arguments):
        monkeypatch.setattr(sys, "argv", ["script", *map(str, arguments)])
        try:
            status = main()
        except SystemExit as e:
            status = e.code
        return status, *capfd.readouterr()

    return call

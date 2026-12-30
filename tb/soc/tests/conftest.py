"""Fixtures for the tests of the system on chip."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import benchmarks as bm

ROOT = bm.ROOT


def make(*args: object) -> None:
    r = subprocess.run(
        ["make", "-s", f"PYTHON={sys.executable}", *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.fixture(scope="session", autouse=True)
def built():
    """Both simulations, the harness, and the programs that the tests run."""
    make("-C", ROOT / "tb/harness", "JOBS=2", bm.FAST_HARNESS)
    make("-C", ROOT / "tb/soc")
    make("-C", ROOT / "sw/soc")
    for platform in ("core", "soc"):
        make("-C", bm.PROGRAMS, f"PLATFORM={platform}", "PROGRAMS=dhrystone statemate")

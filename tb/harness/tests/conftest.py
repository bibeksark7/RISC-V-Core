"""Fixtures shared by the harness tests."""

import pytest
from harness_util import HARNESS_DIR, run


@pytest.fixture(scope="session", autouse=True)
def built():
    """Build both harness variants and the memory model unit test (at most 2 jobs)."""
    r = run(["make", "-s", "-C", HARNESS_DIR, "all", "JOBS=2"])
    assert r.returncode == 0, r.stdout + r.stderr

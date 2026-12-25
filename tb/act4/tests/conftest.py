"""Fixtures of the tests of the compliance runner."""

import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import act4_compliance as ac
from harness_util import HARNESS_DIR, run


@pytest.fixture(scope="session", autouse=True)
def built():
    """The core. The tests are built by scripts/build_act4_tests.sh, not here."""
    r = run(["make", "-s", "-C", HARNESS_DIR, ac.HARNESS, "JOBS=2"])
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.fixture
def runner(monkeypatch, capfd):
    """runner(*arguments): exit status, standard output, standard error."""

    def call(*arguments):
        monkeypatch.setattr(sys, "argv", ["act4_compliance", *map(str, arguments)])
        try:
            status = ac.main()
        except SystemExit as e:
            status = e.code
        return status, *capfd.readouterr()

    return call


@pytest.fixture
def tests_copy(tmp_path):
    """A copy of the compliance tests that may be changed."""
    return Path(shutil.copytree(ac.TESTS, tmp_path / "tests"))

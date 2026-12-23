"""Tests for scripts/check_rtl.py: it accepts the RTL style of this project and
rejects one module for each rule, for the right reason."""

import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[2] / "scripts" / "check_rtl.py"


def check(folder: Path) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPT), str(folder)]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=300)


def test_good_modules_pass():
    r = check(HERE / "good")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "PASS  style_good" in r.stdout and "PASS  style_compare" in r.stdout
    assert "2 modules checked, 0 failed" in r.stdout


@pytest.mark.parametrize(
    ("module", "step", "message"),
    [
        ("lint_width", "lint", "WIDTHTRUNC"),
        ("latch", "Yosys", "found logic loop in module latch"),
        ("explicit_latch", "Yosys", "$dlatch"),
        ("comb_loop", "Yosys", "found logic loop in module comb_loop"),
        ("async_reset", "Yosys", "selection is not empty"),
        ("not_synthesizable", "Yosys", "fopen"),
    ],
)
def test_bad_module_fails(module, step, message):
    r = check(HERE / "bad" / module)
    assert r.returncode == 1, r.stdout + r.stderr
    assert f"FAIL  {module} ({step})" in r.stdout
    assert message in r.stdout


def test_module_must_have_the_file_name():
    r = check(HERE / "bad" / "wrong_name")
    assert r.returncode == 1
    assert "must hold one module or package named wrong_name" in r.stderr


def test_every_bad_module_is_tested():
    parametrized = {case[0] for case in test_bad_module_fails.pytestmark[0].args[1]}
    assert {d.name for d in (HERE / "bad").iterdir()} == parametrized | {"wrong_name"}

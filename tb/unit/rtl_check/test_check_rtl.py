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
    assert "2 modules and 0 more configurations checked, 0 failed" in r.stdout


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


def test_bad_configuration_fails():
    """The module is good with its defaults and bad in two other configurations: one set
    by a parameter, one by a macro."""
    r = check(HERE / "bad" / "bad_configuration")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "PASS  bad_configuration\n" in r.stdout
    assert "PASS  bad_configuration WIDTH=3\n" in r.stdout
    assert "FAIL  bad_configuration WIDTH=5 (lint)" in r.stdout
    assert "FAIL  bad_configuration +WITH_LATCH (Yosys)" in r.stdout
    assert "1 modules and 3 more configurations checked, 2 failed" in r.stdout


def test_small_settings_are_for_yosys_only(tmp_path):
    """The lint would fail with the first setting, Yosys fails with the second one."""
    module = (HERE / "bad" / "bad_configuration" / "bad_configuration.sv").read_text()
    (tmp_path / "bad_configuration.sv").write_text(module)
    configurations = tmp_path / "configurations.txt"
    configurations.write_text("small bad_configuration WIDTH=5\n")
    r = check(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "1 modules and 0 more configurations checked, 0 failed" in r.stdout
    configurations.write_text("small bad_configuration +WITH_LATCH\n")
    r = check(tmp_path)
    assert r.returncode == 1
    assert "FAIL  bad_configuration (Yosys)" in r.stdout


@pytest.mark.parametrize(
    "line", ["other WIDTH=3", "style_good", "style_good WIDTH", "small style_good", "small"]
)
def test_configuration_file_must_be_valid(tmp_path, line):
    for f in (HERE / "good").glob("*.sv"):
        (tmp_path / f.name).write_text(f.read_text())
    (tmp_path / "configurations.txt").write_text(line + "\n")
    r = check(tmp_path)
    assert r.returncode == 1
    assert "configurations.txt: " in r.stderr


def test_every_bad_module_is_tested():
    parametrized = {case[0] for case in test_bad_module_fails.pytestmark[0].args[1]}
    others = {"wrong_name", "bad_configuration"}
    assert {d.name for d in (HERE / "bad").iterdir()} == parametrized | others

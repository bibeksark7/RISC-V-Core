"""The fact behind the explanations in tb/cov/code_goals.py: Verilator's line coverage gives a
case item that ends in return the count 0, although it runs.

If a new version of Verilator counts these items, this test fails. The explanations are then
wrong and have to go.
"""

import re
import subprocess
from pathlib import Path

import pytest
from code_coverage import EXPLAINED, ROOT
from code_goals import RETURN

SOURCE = Path(__file__).with_name("return_case.sv")
BUILD = ROOT / "build" / "verilator_return"
CALLS = 80
EACH = CALLS // 4  # calls of each item


@pytest.fixture(scope="module")
def run() -> tuple[list[list[str]], dict[str, int]]:
    """What each call printed, and the count of each case item by the text of its line."""
    command = ["verilator", "--binary", "--coverage-line", "-Wall", "-j", "1"]
    command += ["--Mdir", str(BUILD), "-o", "return_case", str(SOURCE)]
    r = subprocess.run(command, capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    data = BUILD / "coverage.dat"
    data.unlink(missing_ok=True)
    command = [str(BUILD / "return_case"), f"+calls={CALLS}", f"+verilator+coverage+file+{data}"]
    r = subprocess.run(command, capture_output=True, text=True, check=True)
    calls = [line.split() for line in r.stdout.splitlines() if re.match(r"[01]{2} ", line)]
    source = SOURCE.read_text().splitlines()
    items = {}
    for line in data.read_text().splitlines():
        if "\x01o\x02case\x01" in line:
            number = int(re.search(r"\x01l\x02(\d+)\x01", line)[1])
            items[" ".join(source[number - 1].split())] = int(line.rsplit(" ", 1)[1])
    return calls, items


def test_every_item_runs(run):
    """Each item has a result of its own, and both functions give it in every call."""
    calls, _ = run
    results = {"00": {"10", "11"}, "01": {"20"}, "10": {"30"}, "11": {"40"}}
    assert len(calls) == CALLS
    for op, wanted in results.items():
        got = [(a, b) for o, a, b in calls if o == op]
        assert len(got) == EACH
        assert {a for a, _ in got} == wanted and all(a == b for a, b in got)


def test_item_that_returns_counts_0(run):
    _, items = run
    returns = {text: count for text, count in items.items() if "return" in text}
    assert len(returns) == 4 and set(returns.values()) == {0}, returns


def test_explanations_are_for_items_that_return():
    lines = [(kind, text) for (_, kind, text), r in EXPLAINED.items() if r.text == RETURN]
    assert lines and all(kind == "case" and re.search(r": +return ", t) for kind, t in lines)


def test_item_that_assigns_counts_its_runs(run):
    """The same case without return: the count is not 0 for another reason, such as inlining."""
    _, items = run
    assigns = {text: count for text, count in items.items() if "by_assignment" in text}
    assert len(assigns) == 4 and set(assigns.values()) == {EACH}, assigns

"""Tests of scripts/code_coverage.py: it must fail whenever a line is neither covered nor explained.

They need no build. The coverage files are written here in Verilator's format.
"""

from collections import Counter

import code_coverage as cc
import pytest
from code_coverage import ROOT, Counts, Point, Reason, check, read_coverage

A = Point("common/a.sv", 2, 5, "if", "2-3")
B = Point("common/a.sv", 4, 5, "else", "")
SOURCE = {"common/a.sv": ["module a;", "    if (x)", "    y = 1;", "    else y = 2;"]}
WHY = {("common/a.sv", "else", "else y = 2;"): Reason("cannot happen")}


def record(file: str, line: int, kind: str, name: str, count: int, lines: str = "") -> str:
    keys = {"f": file, "l": line, "n": 5, "t": kind, "page": f"v_{kind}/a", "o": name}
    keys |= {"S": lines} if lines else {}
    return "C '" + "".join(f"\x01{k}\x02{v}" for k, v in keys.items()) + f"\x01h\x02TOP.a' {count}"


def test_covered_and_explained_points_pass():
    uncovered, errors = check(Counter({A: 3, B: 0}), SOURCE, WHY, {})
    assert errors == []
    assert uncovered == [(B, "cannot happen")]


def test_uncovered_point_without_a_reason_fails():
    for explained in ({}, {("common/a.sv", "else", "else y = 2;"): Reason(" ")}):
        _, errors = check(Counter({A: 3, B: 0}), SOURCE, explained, {})
        assert errors == ["not covered and not explained: common/a.sv:4 else"]


def test_reason_for_a_covered_point_fails():
    _, errors = check(Counter({A: 3, B: 1}), SOURCE, WHY, {})
    assert errors == ["an explanation for 0 uncovered points: common/a.sv | else | else y = 2;"]


def test_reason_for_changed_code_fails():
    changed = {"common/a.sv": [*SOURCE["common/a.sv"][:3], "    else y = 3;"]}
    _, errors = check(Counter({A: 3, B: 0}), changed, WHY, {})
    assert len(errors) == 2  # the point has no reason, and the reason no point


def test_reason_must_name_one_point():
    twice = Point("common/a.sv", 4, 9, "else", "")
    _, errors = check(Counter({A: 3, B: 0, twice: 0}), SOURCE, WHY, {})
    assert errors == ["an explanation for 2 uncovered points: common/a.sv | else | else y = 2;"]


@pytest.mark.parametrize("name", ["insn.retired.no_such", next(iter(cc.EXCLUDED))])
def test_reason_with_a_bin_that_need_not_be_hit_fails(name):
    key = ("common/a.sv", "else", "else y = 2;")
    _, errors = check(Counter({A: 3, B: 0}), SOURCE, {key: Reason("runs", (name,))}, {})
    assert errors == [f"common/a.sv:4: {name} is not a bin that must be hit"]


def test_file_that_is_not_measured_fails():
    source = SOURCE | {"common/b.sv": ["module b;"]}
    count = Counter({A: 3, B: 1})
    assert check(count, source, {}, {})[1] == ["no points in common/b.sv"]
    assert check(count, source, {}, {"common/b.sv": "types"})[1] == []
    assert check(count, source, {}, {"common/b.sv": "", "common/a.sv": ""})[1] == [
        "listed without points, but has some: common/a.sv"
    ]


def test_two_builds_are_put_together():
    """By place and kind, also when a path has '..', and only for files in rtl/."""
    rtl = ROOT / "rtl"
    programs = read_coverage(
        "\n".join(
            [
                record(f"{rtl}/common/alu.sv", 20, "line", "case", 0, "20"),
                record(f"{rtl}/common/alu.sv", 21, "line", "case", 7, "21"),
                record(f"{rtl}/common/alu.sv", 9, "toggle", "i_a[0]:0->1", 4),
                record(f"{ROOT}/tb/sva/fetch_sva.sv", 9, "line", "block", 1, "9"),
            ]
        )
    )
    unit = read_coverage(record(f"{ROOT}/tb/../rtl/common/alu.sv", 20, "line", "case", 2, "20"))
    assert len(programs.lines) == 2 and len(programs.toggles) == 1
    both = Counts()
    both.add(programs)
    both.add(unit)
    assert sorted(both.lines.values()) == [2, 7]


def test_failed_run_is_an_error(monkeypatch, capsys):
    """Its counts are missing, so its result must not get lost."""
    point = Point("common/alu.sv", 20, 5, "case", "20")
    good = Counts(Counter({point: 1}))
    monkeypatch.setattr(cc.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(cc, "ProcessPoolExecutor", cc.ThreadPoolExecutor)
    monkeypatch.setattr(cc, "unit_folders", lambda: [ROOT / "tb/unit/alu"])
    monkeypatch.setattr(cc, "check", lambda *a: ([], []))
    monkeypatch.setattr(cc, "run_unit_tests", lambda folder: ("pass", good))
    monkeypatch.setattr(cc.sys, "argv", ["code_coverage.py"])
    monkeypatch.setattr(cc, "run_program", lambda program: ("pass", good))
    assert cc.main() == 0
    monkeypatch.setattr(
        cc, "run_program", lambda p: ("MISMATCH", Counts()) if p == "hazards" else ("pass", good)
    )
    assert cc.main() == 1
    assert "BAD: hazards: MISMATCH" in capsys.readouterr().out
    monkeypatch.setattr(cc, "run_program", lambda program: ("pass", good))
    monkeypatch.setattr(cc, "run_unit_tests", lambda folder: ("failed", Counts()))
    assert cc.main() == 1
    assert "BAD: unit tests alu: failed" in capsys.readouterr().out


def test_unit_tests_that_fail_are_reported(monkeypatch):
    monkeypatch.setattr(cc, "UNIT_BUILD", ROOT / "build" / "code_coverage_test")
    result, counts = cc.run_unit_tests(ROOT / "tb" / "unit" / "no_such_folder")
    assert result.startswith("failed") and not counts.lines


def test_percent_rounds_down():
    assert cc.percent(9999, 10000) == "99.9%" and cc.percent(3, 3) == "100.0%"

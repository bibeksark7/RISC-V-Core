"""Measure the line and toggle coverage of the RTL and explain every line that is not covered.

Two sources, both with every check of a normal run:

  programs    the random and directed programs of the functional coverage report
              (scripts/coverage.py), in lockstep with Spike, on a harness build that counts
              lines and toggles (inorder-code)
  unit tests  every test of tb/unit that runs the real RTL. A test with a deliberate error in
              the RTL is not measured.

A point is a block of lines that run together, such as a branch of an if or an item of a
case, or an if without else that is not taken ("else" with no lines). The builds have some
of the same modules, so points are put together by file, line, column and kind. Only files
in rtl/ count. `assign` statements have no points: their signals are in the toggle counts.

The goal: each point is covered by one of the sources, or has an explanation in EXPLAINED of
tb/cov/code_goals.py. An explanation for a covered point, or for no point, is an error, so the
list cannot grow old. An explanation can name bins of the functional coverage that show that the
line runs; the coverage report requires that the same programs hit them. A file of rtl/ without
points must be in NO_POINTS there.
Toggle coverage has no goal.

Prints the points and toggles of each file, then every uncovered point with its explanation.
There are no dates or paths in it, so the report can be made again and compared. Exits 1 if a
run fails or a point is not covered and not explained.

  --jobs N   programs at a time (default 2); at most 2 folders of unit tests run at a time
  --report   refuse to run if a source has changes

Usage (after `source scripts/tool_env.sh`):
    python scripts/code_coverage.py [--jobs N]
    python scripts/code_coverage.py --report > reports/code_coverage_inorder.txt
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import random_programs
from core_programs import DIRECTED_BUILD
from harness_util import DIRECTED, ROOT
from random_programs import Job, compile_program, output, read_seeds, simulate

sys.path.insert(0, str(ROOT / "tb" / "cov"))
from code_goals import EXPLAINED, NO_POINTS, Reason
from goals import EXCLUDED, INORDER_BINS, RVFI_BINS

HARNESS = ROOT / "build" / "harness" / "inorder-code" / "Vtb"
UNIT_BUILD = ROOT / "build" / "code_coverage"
SOURCES = ("rtl", "tb/harness", "tb/sva", "tb/cov", "tb/random", "tb/unit", "sw/directed")
SAMPLE = 5  # seeds of each line of the fixed list, as in scripts/coverage.py
DIRECTED_DELAYS = "default"


class Point(NamedTuple):
    file: str  # below rtl/
    line: int
    column: int
    kind: str  # of a line point: block, if, else, elsif, case; of a toggle: the bit and the edge
    lines: str  # the lines that it covers, "" for an else without code


@dataclass
class Counts:
    """Every point with its count, also those with 0."""

    lines: Counter[Point] = field(default_factory=Counter)
    toggles: Counter[Point] = field(default_factory=Counter)

    def add(self, other: Counts) -> None:
        # update() keeps the points that are 0.
        self.lines.update(other.lines)
        self.toggles.update(other.toggles)


def read_coverage(text: str, rtl: Path = ROOT / "rtl") -> Counts:
    counts = Counts()
    for line in text.splitlines():
        found = re.fullmatch(r"C '(.*)' (\d+)", line)
        if not found:
            continue
        keys = dict(f.split("\x02", 1) for f in found[1].split("\x01") if "\x02" in f)
        path = Path(os.path.normpath(keys["f"]))
        if not path.is_relative_to(rtl):
            continue
        name = str(path.relative_to(rtl))
        point = Point(name, int(keys["l"]), int(keys["n"]), keys["o"], keys.get("S", ""))
        kind = {"line": counts.lines, "toggle": counts.toggles}[keys["t"]]
        kind[point] += int(found[2])
    return counts


# ------------------------------------------------------------------------- runs


def run_program(program: Job | str) -> tuple[str, Counts]:
    with tempfile.TemporaryDirectory(dir=random_programs.BUILD) as name:
        coverage = Path(name) / "coverage.dat"
        if isinstance(program, Job):
            elf = compile_program(program, Path(name))
            seed, delays = program.seed, program.delays
        else:
            elf, seed, delays = DIRECTED_BUILD / f"{program}.elf", 1, DIRECTED_DELAYS
        run = simulate(HARNESS, elf, seed, delays, "--coverage", coverage)
        if run.result != "pass":
            return f"{run.result}\n{run.log[-3000:]}", Counts()
        return "pass", read_coverage(coverage.read_text())


def run_unit_tests(folder: Path) -> tuple[str, Counts]:
    """The tests of one folder of tb/unit."""
    build = UNIT_BUILD / folder.name
    for old in build.glob("*/coverage-*.dat"):
        old.unlink()
    env = os.environ | {"UNIT_COVERAGE": str(build), "JOBS": "1"}
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", folder]
    r = subprocess.run([str(c) for c in command], env=env, capture_output=True, text=True)
    if r.returncode != 0:
        return f"failed\n{r.stdout[-3000:]}{r.stderr[-1000:]}", Counts()
    counts = Counts()
    for data in sorted(build.glob("*/coverage-*.dat")):
        counts.add(read_coverage(data.read_text()))
    return "pass", counts


def unit_folders() -> list[Path]:
    """Folders with a test that runs RTL in a simulator."""
    return sorted({f.parent for f in (ROOT / "tb" / "unit").glob("*/cocotb_*.py")})


# ----------------------------------------------------------------------- goals


def explained_as(point: Point, source: dict[str, list[str]]) -> tuple[str, str, str]:
    """How tb/cov/code_goals.py names a point: by its text, which moves with the code."""
    return point.file, point.kind, source[point.file][point.line - 1].strip()


def check(
    lines: Counter[Point],
    source: dict[str, list[str]],
    explained: dict[tuple[str, str, str], Reason],
    no_points: dict[str, str],
) -> tuple[list[tuple[Point, str]], list[str]]:
    """The uncovered points with their explanations, and what is wrong."""
    errors, uncovered, used = [], [], Counter()
    for point in sorted(p for p, count in lines.items() if not count):
        key = explained_as(point, source)
        used[key] += 1
        reason = explained.get(key, Reason(""))
        shown = f" Shown by the bins {', '.join(reason.bins)}." if reason.bins else ""
        uncovered.append((point, reason.text + shown))
        if not reason.text.strip():
            errors.append(f"not covered and not explained: {point.file}:{point.line} {point.kind}")
        for name in set(reason.bins) - ((RVFI_BINS | INORDER_BINS) - EXCLUDED.keys()):
            errors.append(f"{point.file}:{point.line}: {name} is not a bin that must be hit")
    for key in explained:
        if used[key] != 1:
            errors.append(f"an explanation for {used[key]} uncovered points: {' | '.join(key)}")
    with_points = {p.file for p in lines}
    for name in sorted(source.keys() - with_points - no_points.keys()):
        errors.append(f"no points in {name}")
    for name in sorted(no_points.keys() & with_points):
        errors.append(f"listed without points, but has some: {name}")
    return uncovered, errors


def percent(part: int, whole: int) -> str:
    # Rounded down, so that 100.0% means all of them.
    return f"{part * 1000 // whole / 10:.1f}%" if whole else "-"


def table(programs: Counter[Point], units: Counter[Point], files: list[str]) -> list[str]:
    """Points of each file: all, covered by the programs, by the unit tests, by either."""
    rows = []
    every = programs.keys() | units.keys()
    for name in [*files, "total"]:
        points = [p for p in every if name in (p.file, "total")]
        if not points:
            continue
        a = sum(programs[p] > 0 for p in points)
        b = sum(units[p] > 0 for p in points)
        both = sum(programs[p] + units[p] > 0 for p in points)
        rows.append(
            f"{name:<28}{len(points):<9}{a:<10}{b:<12}{both:<9}{percent(both, len(points))}"
        )
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "2")))
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    header = []
    if args.report:
        changes = output("git", "status", "--porcelain", "--", *SOURCES)
        if changes:
            sys.exit(f"code_coverage: changes that are not committed:\n{changes}")
        header = [f"# {p}: {output('git', 'rev-parse', f'HEAD:{p}')}" for p in SOURCES]

    make = ["make", "-s", "-C", str(ROOT / "tb/harness"), "JOBS=2", "code_coverage"]
    subprocess.run(make, check=True, stdout=sys.stderr)
    make = ["make", "-s", "-C", str(ROOT / "sw/directed"), "all"]
    subprocess.run(make, check=True, stdout=sys.stderr)
    random_programs.BUILD.mkdir(parents=True, exist_ok=True)
    seeds = read_seeds(random_programs.SEEDS.read_text())
    programs: list[Job | str] = [j for group in seeds for j in group[:SAMPLE]]
    programs += DIRECTED
    folders = unit_folders()

    errors = []
    by_programs, by_units = Counts(), Counts()
    # The unit tests are builds, so there are never more than two at a time; the programs
    # start when they are done.
    with ThreadPoolExecutor(max_workers=2) as pool:
        for folder, (result, counts) in zip(
            folders, pool.map(run_unit_tests, folders), strict=True
        ):
            if result != "pass":
                errors.append(f"unit tests {folder.name}: {result}")
            by_units.add(counts)
    with ProcessPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for program, (result, counts) in zip(
            programs, pool.map(run_program, programs), strict=True
        ):
            if result != "pass":
                name = program.text() if isinstance(program, Job) else program
                errors.append(f"{name}: {result}")
            by_programs.add(counts)

    rtl = ROOT / "rtl"
    source = {str(f.relative_to(rtl)): f.read_text().splitlines() for f in rtl.rglob("*.sv")}
    lines = Counter(by_programs.lines)
    lines.update(by_units.lines)
    uncovered, goal_errors = check(lines, source, EXPLAINED, NO_POINTS)

    print("# Line and toggle coverage of the RTL of the in-order core.", end="")
    print(" Generated by scripts/code_coverage.py; do not edit." if args.report else "")
    print("\n".join(header), end="\n" if header else "")
    print(f"# {len(programs) - len(DIRECTED)} random programs, {len(DIRECTED)} directed programs,")
    print(f"# unit tests of {', '.join(f.name for f in folders)}.")
    print("# A line point is a block of lines that run together, or an if without else that is")
    print("# not taken. assign statements have no line points, only toggles.")
    files = sorted(source)
    columns = f"{'file':<28}{'points':<9}{'programs':<10}{'unit tests':<12}{'either':<9}covered"
    print("\n## Line points\n" + columns)
    print("\n".join(table(by_programs.lines, by_units.lines, files)))
    print("\n## Toggles: each bit of each signal, 0 to 1 and 1 to 0. No goal.\n" + columns)
    print("\n".join(table(by_programs.toggles, by_units.toggles, files)))
    print("\n## Files without line points")
    print("\n".join(f"{name}\n    {reason}" for name, reason in NO_POINTS.items()))
    print("\n## Line points that nothing covers")
    for point, reason in uncovered:
        text = source[point.file][point.line - 1].strip()
        where = f"{point.file}:{point.line} ({point.kind}"
        print(f"{where}{f', lines {point.lines}' if point.lines else ', no code'}): {text}")
        print(f"    {reason or 'NOT EXPLAINED'}")
    print(
        f"\n# {len(lines)} line points: {len(lines) - len(uncovered)} covered, "
        f"{len(uncovered)} not covered, {sum(bool(r) for _, r in uncovered)} of these explained."
    )
    print(f"# {len(programs) + len(folders)} programs and test folders: {len(errors)} errors.")
    for error in errors + goal_errors:
        print(f"BAD: {error}")
    return 1 if errors or goal_errors else 0


if __name__ == "__main__":
    sys.exit(main())

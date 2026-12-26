"""Measure the functional coverage of the in-order core and check it against the goals.

The programs are the first seeds of every line of the fixed list of random programs
(tb/random/seeds.txt) and the directed programs of sw/directed. They run in lockstep
with Spike on the harness build that counts coverage (tb/cov/*.sv). A run that does not
pass is an error, and its counts are not used.

The bins that the RVFI port shows are counted a second time from the trace of the same
run, by tb/cov/trace_count.py. For every run and every such bin both counts must be equal.
Of the bins inside the core, those that the trace or the memory models of the harness can
count, alone or as a sum, are compared as well (tb/cov/second_count.py).

The goal: every bin of tb/cov/goals.py is hit by the random programs alone, except those
listed there as excluded. An excluded bin that is hit by any program, a bin without a
goal, and a goal without a bin are errors.

Prints one line per bin with its count in the random programs, in the directed programs
and, for the bins on RVFI, from the traces; then the sums of bins inside the core with their
second counts, the excluded bins with their reasons and the totals. There are no dates or
paths in it, so the report can be made again and compared. Exits 1 if a goal is not met or
anything else is wrong.

  --sample N      the first N seeds of each line of the list (default 5)
  --without KIND  leave out kinds of snippets (see tb/random/generate.py)
  --no-directed   only the random programs
  --report        refuse to run if a source has changes

Usage (after `source scripts/tool_env.sh`):
    python scripts/coverage.py [options]
    python scripts/coverage.py --report > reports/coverage_inorder.txt
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

import random_programs
from core_programs import DIRECTED_BUILD
from harness_util import DIRECTED, ROOT
from random_programs import KINDS, Job, compile_program, output, read_seeds, simulate

sys.path.insert(0, str(ROOT / "tb" / "cov"))
from goals import EXCLUDED, INORDER_BINS, RVFI_BINS
from second_count import Sum, second_counts, sum_differences
from trace_count import count_trace

HARNESS = ROOT / "build" / "harness" / "inorder-cov" / "Vtb"
SOURCES = {
    "rtl": "rtl",
    "harness": "tb/harness",
    "coverage": "tb/cov",
    "random": "tb/random",
    "directed": "sw/directed",
}
# Memory delays of the directed programs, which run once.
DIRECTED_DELAYS = "default"


def bin_name(hierarchy: str) -> str | None:
    """The name of tb/cov/goals.py for <group>.<coverpoint>.<bin> of the simulator.

    None for a coverpoint that is only an axis of a cross. A trailing underscore only
    keeps a name from being a SystemVerilog keyword, and the simulator numbers the bins of an
    array from 0.
    """
    group, point, rest = hierarchy.split(".", 2)
    if point.startswith("x_"):
        return None
    parts = [p.removesuffix("_") for p in rest.strip("<>").split(",")]
    parts = [
        re.sub(r"(mhpm\w+?)(h?)\[(\d+)\]", lambda m: f"{m[1]}{int(m[3]) + 3}{m[2]}", part)
        for part in parts
    ]
    return ".".join((group, point, *parts))


def read_coverage(text: str) -> Counter[str]:
    """Every bin of a coverage file with its count, also those with 0."""
    count: Counter[str] = Counter()
    for line in text.splitlines():
        # The module's parameters are part of the name: rvfi_cov#(1,32'h80000000).cg_insn...
        found = re.fullmatch(r"C '.*\x01h\x02\w+_cov(?:#\([^)]*\))?\.cg_([^\x01]+)' (\d+)", line)
        name = bin_name(found[1]) if found else None
        if name:
            count[name] += int(found[2])
    return count


@dataclass
class Counts:
    """One run. The counts are empty if the result is not "pass"."""

    result: str
    simulator: Counter[str] = field(default_factory=Counter)
    trace: Counter[str] = field(default_factory=Counter)
    sums: list[Sum] = field(default_factory=list)


def run_job(harness: Path, program: Job | str) -> Counts:
    """Run a random program or a directed one, given by its name, and count its bins."""
    with tempfile.TemporaryDirectory(dir=random_programs.BUILD) as name:
        folder = Path(name)
        coverage, trace = folder / "coverage.dat", folder / "trace.txt"
        options = ("--coverage", coverage, "--trace", trace)
        if isinstance(program, Job):
            elf = compile_program(program, folder)
            run = simulate(harness, elf, program.seed, program.delays, *options)
        else:
            elf = DIRECTED_BUILD / f"{program}.elf"
            run = simulate(harness, elf, 1, DIRECTED_DELAYS, *options)
        if run.result != "pass":
            return Counts(f"{run.result}\n{run.log[-3000:]}")
        lines = trace.read_text().splitlines()
        simulator = read_coverage(coverage.read_text())
        return Counts("pass", simulator, count_trace(lines), second_counts(run.log, lines))


def differences(simulator: Counter[str], trace: Counter[str]) -> list[str]:
    """Bins on RVFI with two different counts. A bin that only one of them has differs."""
    names = {n for n in simulator if n not in INORDER_BINS} | trace.keys()
    return [
        f"{n}: {simulator.get(n, 'no such bin')} in the simulator, {trace[n]} in the trace"
        for n in sorted(names)
        if simulator.get(n) != trace[n]
    ]


def check_goals(random: Counter[str], directed: Counter[str]) -> list[str]:
    """What is wrong with the counts. random must have an entry for every bin."""
    goals = RVFI_BINS | INORDER_BINS
    errors = [f"no goal for the bin {n}" for n in sorted(random.keys() - goals)]
    errors += [f"no bin for the goal {n}" for n in sorted(goals - random.keys())]
    for name in sorted(goals & random.keys()):
        if name in EXCLUDED:
            if random[name] or directed[name]:
                errors.append(f"excluded, but hit: {name}")
        elif not random[name]:
            errors.append(f"not hit by the random programs: {name}")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sample", type=int, default=5, metavar="N")
    ap.add_argument("--without", nargs="+", choices=KINDS, default=[], metavar="KIND")
    ap.add_argument("--no-directed", action="store_true")
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "2")))
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.report and (args.without or args.no_directed or args.sample != 5):
        ap.error("--report measures the complete set of programs")
    header = []
    if args.report:
        changes = output("git", "status", "--porcelain", "--", *SOURCES.values())
        if changes:
            sys.exit(f"coverage: changes that are not committed:\n{changes}")
        header = [f"# {p}: {output('git', 'rev-parse', f'HEAD:{p}')}" for p in SOURCES.values()]

    make = ["make", "-s", "-C", str(ROOT / "tb/harness"), "JOBS=2", "coverage"]
    subprocess.run(make, check=True, stdout=sys.stderr)
    random_programs.BUILD.mkdir(parents=True, exist_ok=True)
    programs: list[Job | str] = [
        Job(j.profile, j.seed, j.delays, tuple(args.without))
        for group in read_seeds(random_programs.SEEDS.read_text())
        for j in group[: args.sample]
    ]
    if not args.no_directed:
        make = ["make", "-s", "-C", str(ROOT / "sw/directed"), "all"]
        subprocess.run(make, check=True, stdout=sys.stderr)
        programs += DIRECTED

    errors = []
    random: Counter[str] = Counter()
    directed: Counter[str] = Counter()
    traces: Counter[str] = Counter()
    sums: dict[str, Sum] = {}
    with ProcessPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        results = pool.map(run_job, [HARNESS] * len(programs), programs)
        for program, run in zip(programs, results, strict=True):
            name = program.text() if isinstance(program, Job) else program
            if run.result != "pass":
                errors.append(f"{name}: {run.result}")
                continue
            errors += [f"{name}: {d}" for d in differences(run.simulator, run.trace)]
            errors += [f"{name}: {d}" for d in sum_differences(run.simulator, run.sums)]
            # update() keeps the bins that are 0.
            (random if isinstance(program, Job) else directed).update(run.simulator)
            traces.update(run.trace)
            for s in run.sums:
                low, high = (sums[s.name].low, sums[s.name].high) if s.name in sums else (0, 0)
                sums[s.name] = replace(s, low=low + s.low, high=high + s.high)
    goal_errors = check_goals(random, directed)

    print("# Functional coverage of the in-order core.", end="")
    print(" Generated by scripts/coverage.py; do not edit." if args.report else "")
    print("\n".join(header), end="\n" if header else "")
    jobs = [p for p in programs if isinstance(p, Job)]
    print(f"# {len(jobs)} random programs, {len(programs) - len(jobs)} directed programs.")
    print("# trace: the count of both kinds of programs from their RVFI traces, by separate code.")
    print("# It must be random + directed. '-': the bin is inside the core; see the sums below.")
    print(f"{'bin':<50}{'random':<10}{'directed':<10}trace")
    for name in sorted(random):
        if name not in EXCLUDED:
            second = traces[name] if name in RVFI_BINS else "-"
            print(f"{name:<50}{random[name]:<10}{directed[name]:<10}{second}")
    print(
        "# sum: bins inside the core that another source counts too, alone or together. Its count"
    )
    print("# is a range where the end of a run hides whether the last instructions are in it.")
    print(f"{'sum':<50}{'bins':<10}{'in core':<12}{'again':<20}source")
    for name, s in sums.items():
        again = str(s.low) if s.low == s.high else f"{s.low} to {s.high}"
        count = sum(random[b] + directed[b] for b in s.bins)
        print(f"sum {name:<46}{len(s.bins):<10}{count:<12}{again:<20}{s.source}")
    print("# excluded: bins that this core cannot hit. A hit is an error.")
    for name, reason in sorted(EXCLUDED.items()):
        print(f"excluded {name:<41}{random[name] + directed[name]:<10}{reason}")
    wanted = (RVFI_BINS | INORDER_BINS) - EXCLUDED.keys()
    hit = sum(random[n] > 0 for n in wanted)
    compared = len(RVFI_BINS & random.keys())
    print(f"# {len(wanted)} bins with a goal: {hit} hit, {len(wanted) - hit} not hit.")
    print(f"# {len(EXCLUDED)} bins excluded.")
    print(f"# {compared} bins counted twice in {len(programs)} runs: {len(errors)} errors.")
    inside = {b for s in sums.values() for b in s.bins}
    print(f"# {len(INORDER_BINS)} bins inside the core, {len(inside)} of them in {len(sums)} sums.")
    for error in errors + goal_errors:
        print(f"BAD: {error}")
    return 1 if errors or goal_errors else 0


if __name__ == "__main__":
    sys.exit(main())

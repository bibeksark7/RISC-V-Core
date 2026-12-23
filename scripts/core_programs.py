"""Run the test programs of the core in lockstep with Spike and report on them.

The programs are every riscv-test of sw/riscv-tests/tests.txt with "yes" in the core
column, and every directed program of sw/directed. Each runs on the harness once
per memory delay profile and seed (docs/spec.md, sections 11.2 and 11.5). A run
passes when the program exits with code 0, every retired packet was compared with
Spike, and no assertion failed. The seed sets the memory delays and the random
values that the core's registers hold before reset.

Prints one line per run: result, packets compared and overrides per sync rule,
then the totals. There are no dates or absolute paths in it, so it can be
regenerated and compared. Exits 1 if a run fails or if a program has no result.

With --report the first lines name the git tree of rtl/ that was tested. This
needs a committed rtl/ and a harness that is up to date with it, so it is an error
when rtl/ has changes; the harness is built first.

Usage (after `source scripts/tool_env.sh` and `make -C tb/harness`):
    python scripts/core_programs.py [--seeds N ...] [--jobs N] [--harness PATH]
    python scripts/core_programs.py --report > reports/core_programs.txt
"""

import argparse
import os
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import product
from pathlib import Path

from riscv_tests_on_spike import BUILD, LIST, ROOT, read_list

sys.path.insert(0, str(ROOT / "tb" / "harness" / "tests"))
from harness_util import DIRECTED, PROFILES, random_state

HARNESS = ROOT / "build" / "harness" / "inorder" / "Vtb"
DIRECTED_BUILD = ROOT / "build" / "directed"
MAX_CYCLES = 5_000_000
TIMEOUT_S = 110
STATUS = {0: "pass", 1: "FAIL", 2: "TIMEOUT", 3: "ERROR", 4: "MISMATCH", 5: "ASSERTION"}


@dataclass
class Run:
    result: str
    packets: int = 0
    sync: str = ""
    log: str = ""


def run_program(harness: Path, elf: Path, profile: str, seed: int) -> Run:
    options = ["--seed", seed, "--max-cycles", MAX_CYCLES, *PROFILES[profile]]
    cmd = [harness, *options, elf, *random_state(seed)]
    try:
        r = subprocess.run(
            [str(c) for c in cmd], capture_output=True, text=True, timeout=TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired:
        return Run("NO RESULT")
    log = r.stdout + r.stderr
    result = STATUS.get(r.returncode, f"STATUS {r.returncode}")
    cosim = re.search(r"cosim compared (\d+) packets; sync overrides: (.*)", log)
    retired = re.search(r"(\d+) instructions retired", log)
    if result != "pass":
        return Run(result, log=log)
    if cosim is None or retired is None or not 0 < int(cosim[1]) == int(retired[1]):
        return Run("NOT COMPARED", log=log)
    return Run(result, int(cosim[1]), cosim[2])


def rtl_tree() -> str:
    """The git tree of rtl/, which must have no changes. Any git error ends the script."""

    def git(*args: str) -> str:
        r = subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True)
        return r.stdout.strip()

    changes = git("status", "--porcelain", "--", "rtl")
    if changes:
        sys.exit(f"core_programs: rtl/ has changes that are not committed:\n{changes}")
    return git("rev-parse", "HEAD:rtl")


def summary(name: str, count: int, seeds: int, runs: list[Run]) -> str:
    good = [r for r in runs if r.result == "pass"]
    sync: Counter[str] = Counter()
    for r in good:
        sync.update({k: int(v) for k, v in (x.split("=") for x in r.sync.split())})
    return (
        f"# {count} {name} x {len(PROFILES)} profiles x {seeds} seeds = {len(runs)} runs: "
        f"{len(good)} pass, {len(runs) - len(good)} do not. "
        f"{sum(r.packets for r in good)} packets compared, "
        f"overrides {' '.join(f'{k}={v}' for k, v in sorted(sync.items()))}."
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--harness", type=Path, default=HARNESS)
    jobs = int(os.environ.get("JOBS", "2"))
    ap.add_argument("--jobs", type=int, default=jobs, help="simulations at a time (default 2)")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    tree = rtl_tree() if args.report else None
    if args.report:
        make = ["make", "-s", "-C", str(ROOT / "tb/harness"), "JOBS=2", str(HARNESS)]
        subprocess.run(make, check=True, stdout=sys.stderr)
    listed = read_list(LIST.read_text())
    tests = [f"{s}-p-{t}" for (s, t), (core, _, _) in listed.items() if core == "yes"]
    excluded = [f"{s}-p-{t}" for (s, t), (core, _, _) in listed.items() if core == "no"]
    for folder in (LIST.parent, ROOT / "sw" / "directed"):
        subprocess.run(["make", "-s", "-C", str(folder), "all"], check=True, stdout=sys.stderr)

    elfs = {t: BUILD / f"{t}.elf" for t in tests}
    elfs |= {p: DIRECTED_BUILD / f"{p}.elf" for p in DIRECTED}
    jobs = list(product(elfs, PROFILES, args.seeds))
    # The directed programs run first: some are much longer than any riscv-test, and
    # one that starts last would run alone.
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        runs = {
            j: pool.submit(run_program, args.harness, elfs[j[0]], *j[1:])
            for j in sorted(jobs, key=lambda j: j[0] not in DIRECTED)
        }
    results = {j: runs[j].result() for j in jobs}

    print("# Test programs on the in-order core in lockstep with Spike.", end="")
    print(" Generated by scripts/core_programs.py; do not edit." if tree else "")
    if tree:
        print(f"# rtl tree: {tree}")
    print(f"{'program':<26}{'profile':<10}{'seed':<6}{'result':<14}{'packets':<9}sync overrides")
    for (program, profile, seed), run in results.items():
        print(f"{program:<26}{profile:<10}{seed:<6}{run.result:<14}{run.packets:<9}{run.sync}")
        if run.result != "pass":
            print(f"{program} {profile} {seed}: {run.result}\n{run.log[-3000:]}", file=sys.stderr)
    for name, programs in (("riscv-tests", tests), ("directed programs", DIRECTED)):
        group = [r for (p, _, _), r in results.items() if p in programs]
        print(summary(name, len(programs), len(args.seeds), group))
    print(f"# not run, because they do not apply to the core: {', '.join(excluded)}")
    return 0 if results and all(r.result == "pass" for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())

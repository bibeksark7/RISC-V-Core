"""Run every riscv-test that applies to the core, in lockstep with Spike.

Each test of sw/riscv-tests/tests.txt with "yes" in the core column runs on the
harness once per memory delay profile and seed (docs/spec.md, sections 11.2 and
11.5). A run passes when the program exits with code 0, every retired packet was
compared with Spike, and no assertion failed.

Prints one line per run: result, packets compared and overrides per sync rule.
There are no dates or absolute paths in it, so it can be regenerated and
compared. Exits 1 if a run fails or if a test has no result.

Usage (after `source scripts/tool_env.sh` and `make -C tb/harness`):
    python scripts/riscv_tests_on_core.py [--seeds N ...] [--harness PATH]
"""

import argparse
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import product
from pathlib import Path

from riscv_tests_on_spike import BUILD, LIST, ROOT, read_list

sys.path.insert(0, str(ROOT / "tb" / "harness" / "tests"))
from harness_util import PROFILES

HARNESS = ROOT / "build" / "harness" / "inorder" / "Vtb"
MAX_CYCLES = 200000
TIMEOUT_S = 60
STATUS = {0: "pass", 1: "FAIL", 2: "TIMEOUT", 3: "ERROR", 4: "MISMATCH", 5: "ASSERTION"}


@dataclass
class Run:
    result: str
    packets: int = 0
    sync: str = ""
    log: str = ""


def run_test(harness: Path, elf: Path, profile: str, seed: int) -> Run:
    cmd = [harness, "--seed", seed, "--max-cycles", MAX_CYCLES, *PROFILES[profile], elf]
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--harness", type=Path, default=HARNESS)
    args = ap.parse_args()

    listed = read_list(LIST.read_text())
    tests = [f"{s}-p-{t}" for (s, t), (core, _, _) in listed.items() if core == "yes"]
    excluded = [f"{s}-p-{t}" for (s, t), (core, _, _) in listed.items() if core == "no"]
    subprocess.run(["make", "-s", "-C", str(LIST.parent), "all"], check=True, stdout=sys.stderr)

    jobs = list(product(tests, PROFILES, args.seeds))
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = pool.map(lambda j: run_test(args.harness, BUILD / f"{j[0]}.elf", *j[1:]), jobs)
        results = dict(zip(jobs, runs, strict=True))

    print("# riscv-tests on the in-order core in lockstep with Spike.")
    print(f"{'test':<26}{'profile':<10}{'seed':<6}{'result':<14}{'packets':<9}sync overrides")
    failed = 0
    for (test, profile, seed), run in results.items():
        print(f"{test:<26}{profile:<10}{seed:<6}{run.result:<14}{run.packets:<9}{run.sync}")
        if run.result != "pass":
            failed += 1
            print(f"{test} {profile} seed {seed}: {run.result}\n{run.log[-3000:]}", file=sys.stderr)
    print(
        f"# {len(tests)} tests x {len(PROFILES)} profiles x {len(args.seeds)} seeds = "
        f"{len(results)} runs: {len(results) - failed} pass, {failed} do not. "
        f"{sum(r.packets for r in results.values())} packets compared."
    )
    print(f"# not run, because they do not apply to the core: {', '.join(excluded)}")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    sys.exit(main())

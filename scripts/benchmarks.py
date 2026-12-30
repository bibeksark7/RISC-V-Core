"""Run CoreMark, Dhrystone and Embench on the core and report the results.

Every program runs twice: in lockstep with Spike, with a memory that answers in one
cycle, and without Spike with the default random delays. The first run gives the scores.
CoreMark accepts a result only from a run of at least 10 seconds, so it also runs that
long, without Spike, once with the seeds for a result and once with those for validation.
The seconds are cycles at 40 MHz, the clock of the FPGA build. Nothing here is measured on
hardware.

A result counts only if all of this holds, otherwise the script exits 1:

- the program ends with exit code 0, and the check that its suite provides passes;
- in lockstep, every retired instruction was compared with Spike;
- mcycle and minstret agree with the cycles and instructions that the simulator counted;
- with the one-cycle memory, the instructions and the stall cycles of the timed part add up
  to its cycles;
- the long runs of CoreMark take at least 10 seconds, pass CoreMark's own validation, and
  need as many cycles for an iteration as the short run in lockstep;
- no program of a suite is missing.

There are no dates or paths in the output, so the report can be made again and compared.
--report refuses to run if a source has changes, and builds the harness first.

Usage (after `source scripts/tool_env.sh` and `make -C tb/harness`):
    python scripts/benchmarks.py [PROGRAM ...]
    python scripts/benchmarks.py --report > reports/benchmarks_inorder.txt
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from random_programs import CROSS, DELAYS, ROOT, STATUS, output

SPIKE_HARNESS = ROOT / "build" / "harness" / "inorder" / "Vtb"
FAST_HARNESS = ROOT / "build" / "harness" / "inorder-norvfi" / "Vtb"
PROGRAMS = ROOT / "sw" / "benchmarks"
BUILD = ROOT / "build" / "benchmarks"
SOURCES = (
    "rtl",
    "tb/harness",
    "sw/benchmarks",
    "sw/common",
    "third_party/coremark",
    "third_party/embench-iot",
    "third_party/riscv-tests",
)
SEED = 1  # of the random delays
MAX_CYCLES = 40_000_000  # twice what the longest program needs with random delays
MAX_CYCLES_LONG = 1_000_000_000  # of the long runs of CoreMark
TIMEOUT_S = 1200  # for a simulation that hangs; the longest run takes about 200 s

CLOCK_HZ = 40_000_000  # as in sw/benchmarks/Makefile
COREMARK_SECONDS = 10
# The two sets of flags, with the short run of each and its long ones.
COREMARK = {
    "coremark-short": ("coremark-performance", "coremark-validation"),
    "coremark-max-short": ("coremark-max-performance", "coremark-max-validation"),
}
LONG_RUNS = {program for long_runs in COREMARK.values() for program in long_runs}
COREMARK_CRCS = {  # the lines that a correct run prints, for the 2K data size
    "performance": ("0xe9f5", "0xe714", "0x1fd7", "0x8e3a"),
    "validation": ("0x18f2", "0xe3c1", "0x0747", "0x8d84"),
}
TOO_SHORT = "ERROR! Must execute for at least 10 secs for a valid result!"
# A short and a long run differ in the first iteration and in the checksums.
ITERATION_TOLERANCE = 0.002
DHRYSTONE_RUNS = 500
VAX_DHRYSTONES = 1757  # Dhrystones per second of the machine that counts as 1 MIPS
# Time of Embench's reference machine at 1 MHz, in ms, for each of its programs.
EMBENCH: dict[str, int] = json.loads(
    (ROOT / "third_party" / "embench-iot" / "baseline-data" / "speed.json").read_text()
)
EMBENCH_COUNT = 19

# After the last read of the counters a program only prints them and stops. That takes about
# 200 cycles when the memory answers in one cycle, and the code is the same in every program.
TAIL = {"no-delay": 300, "default": 2000}
# The linker shortens some address calculations, depending on where the data is.
TAIL_SPREAD = 2
# The counters of the timed part are read one after the other, not in the same cycle.
READ_SKEW = 40
STALLS = ("load_use", "muldiv", "fetch", "dmem")


@dataclass(frozen=True)
class Job:
    program: str
    delays: str
    lockstep: bool

    def text(self) -> str:
        return f"{self.program} ({self.delays}{', lockstep' if self.lockstep else ''})"


@dataclass
class Run:
    log: str = ""
    errors: list[str] = field(default_factory=list)
    timed: dict[str, int] = field(default_factory=dict)
    tail: tuple[int, int] = (0, 0)  # cycles and instructions after the last counter read

    @property
    def cycles(self) -> int:
        return self.timed["cycles"]

    @property
    def ipc(self) -> float:
        return self.timed["instructions"] / self.cycles


# ---------------------------------------------------------------- result of a program


def coremark_errors(program: str, log: str) -> list[str]:
    """CoreMark always ends with exit code 0, so its output decides."""
    kind = "validation" if program.endswith("validation") else "performance"
    names = ("seedcrc", "[0]crclist", "[0]crcmatrix", "[0]crcstate")
    errors = []
    for name, crc in zip(names, COREMARK_CRCS[kind], strict=True):
        if not re.search(rf"^{re.escape(name)} *: {crc}$", log, re.MULTILINE):
            errors.append(f"{name} is not {crc}")
    messages = [line for line in log.splitlines() if "ERROR" in line]
    if program.endswith("short"):
        messages = [line for line in messages if line != TOO_SHORT]
    elif "Correct operation validated." not in log:
        errors.append("CoreMark does not say that the operation is validated")
    return errors + messages


def dhrystone_errors(log: str) -> list[str]:
    """The program prints each final value and, below it, what it should be."""
    pairs = re.findall(r"^ *(\S+): +(.*)\n +should be: +(.*)$", log, re.MULTILINE)
    errors = [] if len(pairs) == 22 else [f"{len(pairs)} final values instead of 22"]
    pointers = set()
    for name, value, expected in pairs:
        if expected.startswith("(implementation-dependent)"):
            pointers.add(value)
            continue
        if expected == "Number_Of_Runs + 10":
            expected = str(DHRYSTONE_RUNS + 10)
        if value != expected:
            errors.append(f"{name} is {value}, should be {expected}")
    if len(pointers) > 1:
        errors.append("the two pointers differ")
    return errors


def suite_errors(program: str, log: str) -> list[str]:
    if program.startswith("coremark"):
        return coremark_errors(program, log)
    if program == "dhrystone":
        return dhrystone_errors(log)
    return []  # Embench gives the result of its check as the exit code


# ----------------------------------------------------------------------------- runs


def numbers(line: str) -> dict[str, int]:
    return {name: int(value, 0) for name, value in re.findall(r"(\w+)=(\w+)", line)}


def check(job: Job, status: int, log: str) -> Run:
    """Everything that can be said about one run on its own."""
    run = Run(log)
    if status != 0:
        run.errors.append(f"the run ends with {STATUS.get(status, f'STATUS {status}')}")
        return run
    timed = re.search(r"^bench: timed (.*)$", log, re.MULTILINE)
    total = re.search(r"^bench: total (.*)$", log, re.MULTILINE)
    end = re.search(r"^harness: PASS exit code 0 after (\d+) cycles, (\d+) instr", log, re.M)
    if not (timed and total and end):
        run.errors.append("NO RESULT")
        return run
    run.errors += suite_errors(job.program, log)
    run.timed = numbers(timed[1])
    counted = numbers(total[1])

    run.tail = (int(end[1]) - counted["cycles"], int(end[2]) - counted["instructions"])
    if not 0 < run.tail[0] <= TAIL[job.delays]:
        run.errors.append(f"mcycle is {counted['cycles']}, the simulator counted {end[1]} cycles")
    if job.lockstep:
        compared = re.search(r"compared (\d+) retired instructions and 0 trap packets$", log, re.M)
        if compared is None or not 0 < int(compared[1]) == int(end[2]):
            run.errors.append("not every instruction was compared with Spike")
        if not 0 < run.tail[1] <= TAIL["no-delay"]:
            run.errors.append(
                f"minstret is {counted['instructions']}, the simulator counted {end[2]}"
            )
    # With slower memory an empty place in the pipeline can close up behind an instruction that
    # waits for data. Its cycle was counted as a stall, but no cycle without a result follows.
    parts = run.timed["instructions"] + sum(run.timed[name] for name in STALLS)
    if job.delays == "no-delay" and abs(parts - run.cycles) > READ_SKEW:
        run.errors.append(f"instructions and stalls are {parts}, cycles are {run.cycles}")
    return run


def simulate(job: Job, spike: Path, fast: Path) -> Run:
    cmd = [spike if job.lockstep else fast, "--seed", SEED, "--max-cycles"]
    cmd.append(MAX_CYCLES_LONG if job.program in LONG_RUNS else MAX_CYCLES)
    cmd += [*DELAYS[job.delays], *([] if job.lockstep else ["--no-cosim"])]
    try:
        r = subprocess.run(
            [str(c) for c in [*cmd, BUILD / f"{job.program}.elf"]],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Run(errors=["NO RESULT"])
    return check(job, r.returncode, r.stdout + r.stderr)


def seconds(run: Run) -> float:
    return run.cycles / CLOCK_HZ


def iterations(run: Run) -> int:
    found = re.search(r"^Iterations +: (\d+)$", run.log, re.MULTILINE)
    return int(found[1]) if found else 0


def compare(runs: dict[Job, Run]) -> list[str]:
    """Errors that only show when several runs are compared."""
    errors = []
    for lockstep in (True, False):
        tails = [
            r.tail for j, r in runs.items() if j.delays == "no-delay" and j.lockstep == lockstep
        ]
        # Without Spike the harness does not count instructions.
        for i, counter in enumerate(("mcycle", "minstret") if lockstep else ("mcycle",)):
            behind = sorted({tail[i] for tail in tails})
            if behind and behind[-1] - behind[0] > TAIL_SPREAD:
                errors.append(f"{counter} is not equally far behind the simulator: {behind}")
    for short, long_runs in COREMARK.items():
        base = runs.get(Job(short, "no-delay", True))
        for program in long_runs:
            run = runs.get(Job(program, "no-delay", False))
            if run is None or base is None:
                continue
            if seconds(run) < COREMARK_SECONDS:
                errors.append(f"{program} takes {seconds(run):.2f} s; raise its iterations")
            if program.endswith("performance"):
                ratio = (run.cycles / iterations(run)) / (base.cycles / iterations(base))
                if abs(ratio - 1) > ITERATION_TOLERANCE:
                    errors.append(f"{program}: an iteration takes {ratio:.4f} of that in {short}")
    return errors


# --------------------------------------------------------------------------- report


def score(program: str, run: Run) -> float:
    """The score of a program at 1 MHz."""
    if program.startswith("coremark"):
        return iterations(run) * 1e6 / run.cycles
    if program == "dhrystone":
        return DHRYSTONE_RUNS * 1e6 / run.cycles / VAX_DHRYSTONES
    return EMBENCH[program] * 1000 / run.cycles


def geometric(values: list[float]) -> tuple[float, float]:
    """Geometric mean and standard deviation, as Embench defines them."""
    logs = [math.log(v) for v in values]
    mean = sum(logs) / len(logs)
    return math.exp(mean), math.exp(math.sqrt(sum((x - mean) ** 2 for x in logs) / len(logs)))


def table(runs: dict[Job, Run], programs: Iterable[str]) -> list[str]:
    lines = [
        f"{'':<20}{'memory answers in one cycle, compared with Spike':<78}random delays",
        f"{'program':<20}{'cycles':>10}{'instr.':>10}{'IPC':>7}{'load-use':>10}{'mul/div':>9}"
        f"{'fetch':>8}{'data':>7}{'score':>9}{'':>8}{'cycles':>10}{'IPC':>7}{'score':>9}",
    ]
    for program in programs:
        run = runs[Job(program, "no-delay", True)]
        slow = runs[Job(program, "default", False)]
        shares = [f"{100 * run.timed[name] / run.cycles:.1f}%" for name in STALLS]
        lines.append(
            f"{program:<20}{run.cycles:>10}{run.timed['instructions']:>10}{run.ipc:>7.3f}"
            f"{shares[0]:>10}{shares[1]:>9}{shares[2]:>8}{shares[3]:>7}{score(program, run):>9.3f}"
            f"{'':>8}{slow.cycles:>10}{slow.ipc:>7.3f}{score(program, slow):>9.3f}"
        )
    return lines


def coremark_lines(runs: dict[Job, Run], compiler: str) -> list[str]:
    lines = [
        f"{'long run':<26}{'iterations':>11}{'cycles':>11}{'seconds':>9}{'cycles/iteration':>18}"
        f"{'CoreMark/MHz':>14}  validated"
    ]
    results = []
    for program in (p for long_runs in COREMARK.values() for p in long_runs):
        run = runs[Job(program, "no-delay", False)]
        lines.append(
            f"{program:<26}{iterations(run):>11}{run.cycles:>11}{seconds(run):>9.2f}"
            f"{run.cycles / iterations(run):>18.1f}{score(program, run):>14.3f}  yes"
        )
        if program.endswith("performance"):
            flags = re.search(r"^Compiler flags +: (.*)$", run.log, re.MULTILINE)
            results.append(
                f"CoreMark/MHz 1.0 : {score(program, run):.3f} / {compiler} {flags[1]} / "
                "static data, on-chip memory model 1:1"
            )
    return [*lines, "", *results]


def versions() -> list[str]:
    """Compiler and library. The report names the sources apart."""
    gcc = output(f"{CROSS}gcc", "-dumpfullversion")
    library = output(
        f"{CROSS}gcc",
        "--specs=picolibc.specs",
        "-dM",
        "-E",
        "-include",
        "picolibc.h",
        "-xc",
        "/dev/null",
    )
    version = re.search(r'__PICOLIBC_VERSION__ "(.*)"', library)
    return [f"GCC{gcc}", version[1] if version else "unknown"]


def job_list(programs: Iterable[str]) -> list[Job]:
    """The longest runs first, so that none of them runs alone at the end."""
    chosen = list(programs)
    jobs = [Job(p, "no-delay", False) for p in chosen if p in LONG_RUNS]
    short = [p for p in chosen if p not in LONG_RUNS]
    return (
        jobs + [Job(p, "no-delay", True) for p in short] + [Job(p, "default", False) for p in short]
    )


def all_programs() -> list[str]:
    coremark = [p for short, long_runs in COREMARK.items() for p in (short, *long_runs)]
    return [*coremark, "dhrystone", *EMBENCH]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("programs", nargs="*", metavar="PROGRAM", help="default: every program")
    ap.add_argument("--spike-harness", type=Path, default=SPIKE_HARNESS)
    ap.add_argument("--fast-harness", type=Path, default=FAST_HARNESS)
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "2")))
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    known = all_programs()
    if set(args.programs) - set(known):
        ap.error(f"the programs are {', '.join(known)}")
    if args.report and (
        args.programs or (args.spike_harness, args.fast_harness) != (SPIKE_HARNESS, FAST_HARNESS)
    ):
        ap.error("--report runs every program on the core, and nothing else")
    if len(EMBENCH) != EMBENCH_COUNT:
        sys.exit(f"benchmarks: Embench has {len(EMBENCH)} programs, not {EMBENCH_COUNT}")
    if args.report:
        changes = output("git", "status", "--porcelain", "--", *SOURCES)
        if changes:
            sys.exit(f"benchmarks: changes that are not committed:\n{changes}")
        make = ["make", "-s", "-C", str(ROOT / "tb/harness"), "JOBS=2"]
        make += [str(SPIKE_HARNESS), str(FAST_HARNESS)]
        subprocess.run(make, check=True, stdout=sys.stderr)

    programs = args.programs or known
    make = ["make", "-s", "-C", str(PROGRAMS), f"PROGRAMS={' '.join(programs)}"]
    subprocess.run(make, check=True, stdout=sys.stderr)
    jobs = job_list(programs)
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        results = pool.map(lambda j: simulate(j, args.spike_harness, args.fast_harness), jobs)
        runs = dict(zip(jobs, results, strict=True))

    bad = [f"BAD: {job.text()}: {error}" for job, run in runs.items() for error in run.errors]
    if not bad:
        bad = [f"BAD: {error}" for error in compare(runs)]
    if bad:
        for job, run in runs.items():
            if run.errors:
                lines = [text for text in run.log.splitlines() if "harness: SYNC" not in text]
                print("\n".join([f"{job.text()}:", *lines[-25:]]), file=sys.stderr)
        print("\n".join(bad))
        return 1

    compiler, library = versions()
    flags = output("make", "-s", "-C", PROGRAMS, "flags").splitlines()
    print("# Benchmarks on the in-order core, in simulation.", end="")
    print(" Generated by scripts/benchmarks.py; do not edit." if args.report else "")
    if args.report:
        for path in SOURCES:
            print(f"# {path}: {output('git', 'rev-parse', f'HEAD:{path}')}")
    print(f"# compiler: {compiler}, C library: picolibc {library}, release build")
    for line in flags:
        print(f"# flags: {line}")
    print(NOTES)
    short = [p for p in programs if Job(p, "no-delay", True) in runs]
    print("\n".join(table(runs, short)))
    if set(EMBENCH) <= set(programs):
        for delays, lockstep in (("no-delay", True), ("default", False)):
            scores = [score(p, runs[Job(p, delays, lockstep)]) for p in EMBENCH]
            mean, deviation = geometric(scores)
            memory = "one-cycle memory" if lockstep else "random delays"
            print(
                f"Embench speed per MHz, {memory}: geometric mean {mean:.3f}, "
                f"geometric standard deviation {deviation:.3f}, {len(scores)} programs"
            )
    if set(programs) >= LONG_RUNS:
        print()
        print("\n".join(coremark_lines(runs, compiler)))
    print()
    lockstep_runs = [run for job, run in runs.items() if job.lockstep]
    compared = sum(int(re.search(r"cosim compared (\d+) retired", r.log)[1]) for r in lockstep_runs)
    print(f"# {len(runs)} runs, all pass. {compared} instructions compared with Spike.")
    return 0


NOTES = """\
#
# Nothing here was measured on hardware. The memory is a model: one port for instructions and
# one for data, each answering in the next cycle, or with the random delays of the default
# profile of the harness (ready in 70% of the cycles, answer after 1 to 4 cycles, seed 1).
#
# load-use, mul/div, fetch, data: share of the cycles that the core waits for that reason.
# Fetch has the two cycles that each taken branch or jump costs. The rest of the cycles
# retire one instruction each. This holds for the one-cycle memory, so only that has shares.
#
# Scores, each for a clock of 1 MHz:
# coremark-*  iterations per second. These short runs only compare the core with Spike. The
#             results that follow CoreMark's rules are those of the long runs below.
# dhrystone   DMIPS: 500 runs of Dhrystone 2.2 of riscv-tests, relative to 1757 per second.
#             Compiler and string functions change this number a lot.
# others      Embench 1.0: speed relative to its reference, a Cortex-M4 (GCC 9.2, -O2, no FPU).
#
# coremark-max-* is CoreMark compiled with OPT_MAX. Everything else uses OPT.
# The long runs take at least 10 seconds at 40 MHz, the clock of the FPGA build.
"""


if __name__ == "__main__":
    sys.exit(main())

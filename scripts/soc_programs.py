"""Run every benchmark on the system on chip and compare it with the core on the harness.

The system runs in simulation with the parameters of the FPGA build, and the text that a program
prints is decoded from its serial output (tb/soc/main.cpp). Every program also runs on the harness,
with a memory that answers in one cycle. Three kinds of runs of the system:

    lockstep   every retired instruction is compared with Spike. Not for the long runs of
               CoreMark, which would take an hour each; the short ones have the same code
    long       the long runs of CoreMark, without Spike
    restart    the reset button is pressed after a million cycles, and again at the end, so the
               program runs twice from the RAM as it was left. Without Spike

A program is good only if all of this holds, otherwise the script exits 1:

- it ends with LEDR0 on, and the check that its suite provides passes;
- the bytes from the serial output are those that the program wrote, and the text is that of the
  harness except for the counters since reset. This includes the cycles, the instructions and the
  stall cycles of the timed part;
- the digits show the result;
- in lockstep, every retired instruction was compared with Spike;
- both runs after a reset, and the one in lockstep, take the same number of cycles.

io_test, the program for the registers and the address map, runs in lockstep with registers that
start with random values.

There are no dates or paths in the output, so the report can be made again and compared.
--report refuses to run if a source has changes, and builds everything first.

Usage (after `source scripts/tool_env.sh`, `make -C tb/harness` and `make -C tb/soc`):
    python scripts/soc_programs.py [PROGRAM ...]
    python scripts/soc_programs.py --report > reports/soc_inorder.txt
"""

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import benchmarks as bm
from benchmarks import Job, Run
from random_programs import ROOT, STATUS, output

SPIKE_SOC = ROOT / "build" / "soc" / "soc" / "Vsoc"
FAST_SOC = ROOT / "build" / "soc" / "soc-norvfi" / "Vsoc"
BUILD = ROOT / "build" / "soc" / "benchmarks"
IO_TEST = ROOT / "build" / "soc" / "programs" / "io_test.elf"
IO_TEXT = b"OK U\x00\xff\x80\x01\xaa3done\n"
SEEDS = (1, 2, 3)  # of the values that registers start with
SOURCES = ("rtl", "tb/soc", "tb/sva", "tb/harness", "sw/soc", *bm.SOURCES[2:])
RESET_AT = 1_000_000


@dataclass(frozen=True)
class SocJob:
    program: str
    kind: str  # lockstep, long or restart

    def text(self) -> str:
        return f"{self.program} ({self.kind})"


@dataclass
class SocRun:
    text: str = ""
    log: str = ""
    errors: list[str] = field(default_factory=list)
    digits: str = ""
    cycles: int = 0
    compared: int = 0


def simulate(cmd: list[object]) -> tuple[SocRun, bytes]:
    """One run of the testbench. Everything that it checks itself is in its exit status."""
    try:
        r = subprocess.run(
            [str(c) for c in cmd], capture_output=True, timeout=bm.TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired:
        return SocRun(errors=["NO RESULT"]), b""
    run = SocRun(r.stdout.decode("ascii", "replace"), r.stderr.decode("ascii", "replace"))
    if r.returncode != 0:
        name = STATUS.get(r.returncode, f"STATUS {r.returncode}")
        run.errors.append(f"the run ends with {name}")
        return run, r.stdout
    end = re.search(
        r"^soc: PASS, digits (\w+), .* of (\d+) cycles, (\d+) instructions retired, "
        r"(\d+) bytes received$",
        run.log,
        re.MULTILINE,
    )
    if not end or int(end[4]) != len(r.stdout):
        run.errors.append("NO RESULT")
        return run, r.stdout
    run.digits, run.cycles = end[1], int(end[2])
    if "--no-cosim" not in cmd:
        compared = re.search(r"compared (\d+) retired instructions and (\d+) trap", run.log)
        run.compared = int(compared[1]) if compared else 0
        if run.compared < int(end[3]) or run.compared == 0:
            run.errors.append("not every instruction was compared with Spike")
    return run, r.stdout


def simulate_program(job: SocJob, spike: Path, fast: Path, folder: Path = BUILD) -> SocRun:
    lockstep = job.kind == "lockstep"
    cmd: list[object] = [spike if lockstep else fast, "--max-cycles"]
    cmd.append(bm.MAX_CYCLES_LONG if job.kind == "long" else bm.MAX_CYCLES)
    cmd += [] if lockstep else ["--no-cosim"]
    cmd += ["--runs", 2, "--reset-at", RESET_AT] if job.kind == "restart" else []
    return simulate([*cmd, folder / f"{job.program}.elf"])[0]


def simulate_io_test(spike: Path, seed: int) -> SocRun:
    options = ["--runs", 2, "--reset-at", 3000]
    options += ["+verilator+rand+reset+2", f"+verilator+seed+{seed}"]
    run, received = simulate([spike, *options, IO_TEST])
    if not run.errors and received != IO_TEXT:
        run.errors.append(f"received {received!r}")
    return run


def without_total(text: str) -> list[str]:
    """The counters since reset include the output of the text, which takes longer on a UART."""
    return [line for line in text.splitlines() if not line.startswith("bench: total ")]


def result(program: str, cycles: int, iterations: int) -> int:
    """What the digits show (bench_result() of each suite)."""
    if program.startswith("coremark"):
        return iterations * 10**9 // cycles
    if program == "dhrystone":
        return bm.DHRYSTONE_RUNS * 10**9 // bm.VAX_DHRYSTONES // cycles
    return cycles // 1000


def compare(program: str, run: SocRun, harness: Run) -> list[str]:
    """Errors of a run on the system, given the run of the same program on the harness."""
    if run.errors or harness.errors:
        return [*run.errors, *(f"on the harness: {error}" for error in harness.errors)]
    errors = bm.suite_errors(program, run.text)
    here, there = without_total(run.text), without_total(harness.log.partition("harness: ")[0])
    if len(here) != len(there):
        errors.append(f"{len(here)} lines of text, {len(there)} on the harness")
    errors += [
        f"the text differs from the harness: {a!r}, {b!r}"
        for a, b in zip(here, there, strict=False)
        if a != b
    ]
    expected = f"{result(program, harness.cycles, bm.iterations(harness)):06d}"
    if run.digits != expected:
        errors.append(f"the digits are {run.digits}, the result is {expected}")
    return errors


def job_list(programs: Iterable[str]) -> list[SocJob]:
    """The longest runs first, so that none of them runs alone at the end."""
    chosen = list(programs)
    short = [p for p in chosen if p not in bm.LONG_RUNS]
    return [
        *(SocJob(p, "long") for p in chosen if p in bm.LONG_RUNS),
        *(SocJob(p, "lockstep") for p in short),
        *(SocJob(p, "restart") for p in short),
    ]


def make(*args: object) -> None:
    command = ["make", "-s", f"PYTHON={sys.executable}", *map(str, args)]
    subprocess.run(command, check=True, stdout=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    known = [*bm.all_programs(), "io_test"]
    ap.add_argument("programs", nargs="*", metavar="PROGRAM", help="default: every program")
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "2")))
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if set(args.programs) - set(known):
        ap.error(f"the programs are {', '.join(known)}")
    if args.report:
        if args.programs:
            ap.error("--report runs every program")
        changes = output("git", "status", "--porcelain", "--", *SOURCES)
        if changes:
            sys.exit(f"soc_programs: changes that are not committed:\n{changes}")
        make("-C", ROOT / "tb/harness", "JOBS=2", bm.FAST_HARNESS)
        make("-C", ROOT / "tb/soc")
    chosen = args.programs or known
    programs = [p for p in chosen if p != "io_test"]
    make("-C", ROOT / "sw/soc")
    for platform in ("core", "soc") if programs else ():
        make("-C", bm.PROGRAMS, f"PLATFORM={platform}", f"PROGRAMS={' '.join(programs)}")

    jobs = job_list(programs)
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        soc = {job: pool.submit(simulate_program, job, SPIKE_SOC, FAST_SOC) for job in jobs}
        core = {
            p: pool.submit(
                bm.simulate, Job(p, "no-delay", False), bm.SPIKE_HARNESS, bm.FAST_HARNESS
            )
            for p in sorted(programs, key=lambda p: p not in bm.LONG_RUNS)
        }
        io = [
            pool.submit(simulate_io_test, SPIKE_SOC, seed)
            for seed in (SEEDS if "io_test" in chosen else ())
        ]
        runs = {job: future.result() for job, future in soc.items()}
        harness = {p: future.result() for p, future in core.items()}
        io_runs = [future.result() for future in io]

    bad = [f"io_test: {error}" for run in io_runs for error in run.errors]
    for job, run in runs.items():
        bad += [f"{job.text()}: {e}" for e in compare(job.program, run, harness[job.program])]
        other = runs.get(SocJob(job.program, "restart"), run)
        if not (run.errors or other.errors) and run.cycles != other.cycles:
            bad.append(f"{job.text()}: {run.cycles} cycles, after a restart {other.cycles}")
    if bad:
        for run in (*runs.values(), *io_runs):
            if run.errors:
                lines = [line for line in run.log.splitlines() if "harness: SYNC" not in line]
                print("\n".join([*run.text.splitlines()[-25:], *lines[-40:]]), file=sys.stderr)
        print("\n".join(f"BAD: {line}" for line in bad))
        return 1

    compiler, library = bm.versions()
    print("# Benchmarks on the system on chip of the DE10-Lite, in simulation.", end="")
    print(" Generated by scripts/soc_programs.py; do not edit." if args.report else "")
    if args.report:
        for path in SOURCES:
            print(f"# {path}: {output('git', 'rev-parse', f'HEAD:{path}')}")
    print(f"# compiler: {compiler}, C library: picolibc {library}, release build")
    print(NOTES)
    if programs:
        print("\n".join(table(programs, runs, harness)))
    for run, seed in zip(io_runs, SEEDS, strict=False):
        print(
            f"io_test, registers start with random values, seed {seed}: {run.compared} "
            f"instructions compared with Spike, {len(run.text)} bytes received"
        )
    compared = sum(run.compared for run in (*runs.values(), *io_runs))
    count = len(runs) + len(io_runs)
    print(f"\n# {count} runs, all pass. {compared} instructions compared with Spike.")
    return 0


def table(programs: list[str], runs: dict[SocJob, SocRun], harness: dict[str, Run]) -> list[str]:
    lines = [
        f"{'':<26}{'timed part':<33}{'whole run':<20}",
        f"{'program':<26}{'cycles':>10}{'instr.':>11}{'harness':>10}{'cycles':>12}{'bytes':>7}"
        f"{'digits':>9}{'Spike':>10}  restart",
    ]
    for program in programs:
        long = program in bm.LONG_RUNS
        run = runs[SocJob(program, "long" if long else "lockstep")]
        timed = bm.numbers(re.search(r"^bench: timed (.*)$", run.text, re.MULTILINE)[1])
        assert timed == harness[program].timed
        lines.append(
            f"{program:<26}{timed['cycles']:>10}{timed['instructions']:>11}{'same':>10}"
            f"{run.cycles:>12}{len(run.text):>7}{run.digits:>9}{run.compared or 'no':>10}  "
            + ("no" if long else "same")
        )
    return lines


NOTES = """\
#
# Nothing here was measured on hardware. The system has the parameters of the FPGA build. Its text
# is decoded from the serial output, one bit after the other.
#
# harness    cycles, instructions and every kind of stall cycle of the timed part, and the whole
#            text, are the same for the core on the harness with a memory that answers in one cycle
# whole run  from the end of the reset until the program turns on LEDR0, with the output
#            of the text at 113636 baud
# digits     what the display shows: CoreMark/MHz and DMIPS/MHz in thousandths, for the others
#            thousands of cycles
# Spike      instructions compared in lockstep
# restart    a run after a reset in the middle, and one more after that, are the same as the first
"""


if __name__ == "__main__":
    sys.exit(main())

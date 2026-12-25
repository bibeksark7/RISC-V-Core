"""Run random programs on the core in lockstep with Spike.

tb/random/generate.py makes a program from a profile and a seed. This script runs every
program of the fixed list tb/random/seeds.txt, each with the memory delays given
there. A run passes when the program exits with code 0, every packet was compared
with Spike, and no assertion failed. The seed also sets the delays of each access and the
random values that the core's registers hold before reset.

Prints one line per run, which has everything needed to repeat it: profile, seed,
delays, the sources (git trees or blobs) and the tool versions, then the result and the
number of instructions that retired and were compared. Instructions that trapped do
not count. A source with "+changed" has changes that are not committed. --replay runs such
a line again and prints everything the harness reports.

The script exits 1 if a run does not pass, whatever the reason, or if the fixed list
gives fewer than 1,000,000 compared instructions for a profile or 10,000,000 in total.
There are no dates or paths in the output, so the report can be made again and compared.

  --sample N       only the first N seeds of each line of the list; no minimum applies
  --new-seeds RUN  also run seeds that no run with another number has: 15 for each profile
  --without KIND   leave out kinds of snippets (see generate.py)
  --harness PATH   another harness build, for example one with a mutant
  --report         refuse to run if a source has changes, and build the harness first

Usage (after `source scripts/tool_env.sh` and `make -C tb/harness`):
    python scripts/random_programs.py [options] [PROFILE ...]
    python scripts/random_programs.py --report > reports/random_inorder.txt
    python scripts/random_programs.py --replay "LINE"
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tb" / "harness" / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tb" / "random"))
from generate import KINDS, PROFILES
from harness_util import ARCH, CROSS, LINK, ROOT, random_state
from harness_util import PROFILES as DELAYS

HARNESS = ROOT / "build" / "harness" / "inorder" / "Vtb"
BUILD = ROOT / "build" / "random"
SEEDS = ROOT / "tb" / "random" / "seeds.txt"
# Everything that a run depends on, apart from the tools.
SOURCES = {
    "rtl": "rtl",
    "harness": "tb/harness",
    "generator": "tb/random/generate.py",
    "linker": "sw/common/link.ld",
}
MIN_PROFILE = 1_000_000
MIN_TOTAL = 10_000_000
FIRST_NEW_SEED = 1_000_000
NEW_SEEDS = 5  # for each profile and delay profile
MAX_CYCLES = 10_000_000
TIMEOUT_S = 110
STATUS = {0: "pass", 1: "FAIL", 2: "TIMEOUT", 3: "ERROR", 4: "MISMATCH", 5: "ASSERTION"}


@dataclass(frozen=True)
class Job:
    profile: str
    seed: int
    delays: str
    without: tuple[str, ...] = ()

    def text(self) -> str:
        without = f" without={','.join(self.without)}" if self.without else ""
        return f"{self.profile:<7} seed={self.seed:<7} delays={self.delays:<8}{without}"


@dataclass
class Run:
    result: str
    retired: int = 0
    traps: int = 0
    log: str = ""


# ------------------------------------------------------------------------ runs


def compile_program(job: Job, folder: Path) -> Path:
    """Generate and assemble the program. An error here is an error of the generator."""
    source, elf = folder / "program.S", folder / "program.elf"
    generate = [sys.executable, ROOT / "tb/random/generate.py", job.profile, job.seed]
    generate += ["--without", *job.without] if job.without else []
    with source.open("w") as out:
        subprocess.run([str(c) for c in generate], check=True, stdout=out)
    link = ["-T", ROOT / "sw/common/link.ld", "-o", elf, source]
    subprocess.run([str(c) for c in [f"{CROSS}gcc", *ARCH, *LINK, *link]], check=True)
    return elf


def simulate(harness: Path, elf: Path, seed: int, delays: str, *options: str | Path) -> Run:
    """Run a program. Only a complete summary of a good run counts as a pass."""
    cmd = [harness, "--seed", seed, "--max-cycles", MAX_CYCLES, *DELAYS[delays], *options, elf]
    try:
        r = subprocess.run(
            [str(c) for c in [*cmd, *random_state(seed)]],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Run("NO RESULT")
    log = r.stdout + r.stderr
    result = STATUS.get(r.returncode, f"STATUS {r.returncode}")
    if result != "pass":
        return Run(result, log=log)
    packets = re.search(r"^harness: cosim compared (\d+) packets;", log, re.MULTILINE)
    kinds = re.search(r"compared (\d+) retired instructions and (\d+) trap packets$", log, re.M)
    end = re.search(r"^harness: PASS exit code 0 .* (\d+) instructions retired$", log, re.MULTILINE)
    if not (packets and kinds and end):
        return Run("NO RESULT", log=log)
    retired, traps = int(kinds[1]), int(kinds[2])
    if not 0 < retired + traps == int(packets[1]) == int(end[1]):
        return Run("NOT COMPARED", log=log)
    return Run(result, retired, traps, log)


def run_job(harness: Path, job: Job) -> Run:
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        try:
            elf = compile_program(job, Path(folder))
        except subprocess.CalledProcessError as e:
            return Run("NOT BUILT", log=str(e))
        return simulate(harness, elf, job.seed, job.delays)


# ---------------------------------------------------------------- seeds, versions


def read_seeds(text: str) -> list[list[Job]]:
    """The jobs of each line of the fixed list. A program may be listed only once."""
    lines = []
    for line in text.splitlines():
        words = line.split("#")[0].split()
        if not words:
            continue
        profile, seeds, delays = words
        first, _, last = seeds.partition("-")
        if profile not in PROFILES or delays not in DELAYS:
            sys.exit(f"random_programs: no such profile or delays: {line}")
        lines.append([Job(profile, s, delays) for s in range(int(first), int(last or first) + 1)])
    jobs = [job for group in lines for job in group]
    if not jobs or len(set(jobs)) != len(jobs):
        sys.exit("random_programs: the list of seeds is empty or has a program twice")
    return lines


def new_jobs(run: int, profiles: Iterable[str]) -> list[Job]:
    """Seeds from the number of a CI run, different for every number."""
    first = FIRST_NEW_SEED + run * NEW_SEEDS * len(DELAYS)
    return [
        Job(profile, first + i * NEW_SEEDS + n, delays)
        for profile in profiles
        for i, delays in enumerate(DELAYS)
        for n in range(NEW_SEEDS)
    ]


def output(*command: str | Path) -> str:
    """Output of a command. Any error of it ends the script."""
    r = subprocess.run(
        [str(c) for c in command], cwd=ROOT, check=True, capture_output=True, text=True
    )
    return r.stdout.strip()


def versions() -> str:
    """The sources and tools of a run, as the last part of its line."""
    words = []
    for name, path in SOURCES.items():
        changed = "+changed" if output("git", "status", "--porcelain", "--", path) else ""
        words.append(f"{name}={output('git', 'rev-parse', '--short=12', f'HEAD:{path}')}{changed}")
    tools = Path(os.environ.get("TOOLS_DIR", Path.home() / "tools"))
    stamp = tools / "spike" / ".source-commit"  # written by scripts/build_spike.sh
    spike = (
        stamp.read_text().strip()
        if stamp.exists()
        else output("git", "-C", tools / "src" / "riscv-isa-sim", "rev-parse", "HEAD")
    )
    words.append(f"spike={spike[:12]}")
    words.append(f"verilator={output('verilator', '--version').split()[1]}")
    words.append(f"gcc={output(f'{CROSS}gcc', '-dumpfullversion')}")
    words.append(f"python={sys.version.split()[0]}")
    return " ".join(words)


# --------------------------------------------------------------------- reports


def totals(jobs: list[Job], runs: list[Run], fixed: int, minimum: bool) -> list[str]:
    """The last lines of the output. A line that starts with "BAD" is a failure.

    fixed: that many jobs, the first ones, are from the fixed list. Only they count
    for the minimum, if there is one.
    """
    lines = []
    count: Counter[str] = Counter()
    for job, run in zip(jobs[:fixed], runs[:fixed], strict=True):
        count[job.profile] += run.retired
    for profile in dict.fromkeys(job.profile for job in jobs):
        mine = [r for j, r in zip(jobs, runs, strict=True) if j.profile == profile]
        good = sum(r.result == "pass" for r in mine)
        lines.append(
            f"# {profile}: {len(mine)} programs, {good} pass, {sum(r.retired for r in mine)} "
            f"instructions compared, {sum(r.traps for r in mine)} traps"
        )
    good = sum(r.result == "pass" for r in runs)
    lines.append(
        f"# total: {len(runs)} programs, {good} pass, {len(runs) - good} do not, "
        f"{sum(r.retired for r in runs)} instructions compared"
    )
    if fixed < len(jobs):
        lines.append(f"# {len(jobs) - fixed} of the programs have new seeds")
    if good < len(runs) or not runs:
        lines.append(f"BAD: {len(runs) - good} of {len(runs)} programs do not pass")
    if minimum:
        for profile in PROFILES:
            if count[profile] < MIN_PROFILE:
                lines.append(
                    f"BAD: {profile} has {count[profile]} compared instructions, "
                    f"fewer than {MIN_PROFILE}"
                )
        if count.total() < MIN_TOTAL:
            lines.append(
                f"BAD: {count.total()} compared instructions in total, fewer than {MIN_TOTAL}"
            )
    else:
        lines.append("# a sample: no minimum number of instructions")
    return lines


def excerpt(log: str) -> str:
    """The start of the mismatch report, or else the end of the log."""
    lines = log.splitlines()
    for i, text in enumerate(lines):
        if "MISMATCH at #" in text:
            return "\n".join(lines[i : i + 12])
    return "\n".join(lines[-12:])


def replay(line: str, harness: Path, tools: str) -> int:
    """Run the program of a line again and print all that the harness says."""
    known = dict(word.split("=", 1) for word in line.split()[1:] if "=" in word)
    without = tuple(known["without"].split(",")) if "without" in known else ()
    job = Job(line.split()[0], int(known["seed"]), known["delays"], without)
    for word in tools.split():
        name, _, now = word.partition("=")
        if known.get(name) != now or now.endswith("+changed"):
            print(f"random_programs: {name} was {known.get(name)}, is {now}", file=sys.stderr)
    run = run_job(harness, job)
    print(f"{job.text()} {tools} result={run.result.replace(' ', '-')}")
    print(run.log, end="")
    return 0 if run.result == "pass" else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("profiles", nargs="*", metavar="PROFILE", help="default: every profile")
    ap.add_argument("--seeds", type=Path, default=SEEDS, help="list of seeds")
    ap.add_argument("--sample", type=int, metavar="N")
    ap.add_argument("--new-seeds", type=int, metavar="RUN")
    ap.add_argument("--without", nargs="+", choices=KINDS, default=[], metavar="KIND")
    ap.add_argument("--harness", type=Path, default=HARNESS)
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "2")))
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--replay", metavar="LINE")
    args = ap.parse_args()
    if set(args.profiles) - set(PROFILES):
        ap.error(f"the profiles are {', '.join(PROFILES)}")
    partial = bool(args.profiles or args.sample or args.without)
    whole = args.seeds == SEEDS and args.harness == HARNESS and args.new_seeds is None
    if args.report and (partial or not whole):
        ap.error("--report runs the fixed list on the core, and nothing else")
    BUILD.mkdir(parents=True, exist_ok=True)
    tools = versions()
    if args.replay:
        return replay(args.replay, args.harness, tools)
    if args.report:
        if "+changed" in tools:
            sys.exit(f"random_programs: changes that are not committed: {tools}")
        make = ["make", "-s", "-C", str(ROOT / "tb/harness"), "JOBS=2", str(HARNESS)]
        subprocess.run(make, check=True, stdout=sys.stderr)

    lines = read_seeds(args.seeds.read_text())
    jobs = [
        Job(job.profile, job.seed, job.delays, tuple(args.without))
        for group in lines
        for job in group[: args.sample]
        if not args.profiles or job.profile in args.profiles
    ]
    fixed = len(jobs)
    if args.new_seeds is not None:
        jobs += new_jobs(args.new_seeds, args.profiles or PROFILES)

    print("# Random programs on the in-order core in lockstep with Spike.", end="")
    print(" Generated by scripts/random_programs.py; do not edit." if args.report else "")
    print("# retired: instructions that retired and were compared. Traps are not among them.")
    if args.report:
        for path in SOURCES.values():
            print(f"# {path}: {output('git', 'rev-parse', f'HEAD:{path}')}")
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        waiting = [pool.submit(run_job, args.harness, job) for job in jobs]
        runs = []
        for job, future in zip(jobs, waiting, strict=True):
            run = future.result()
            runs.append(run)
            result = run.result.replace(" ", "-")
            line = f"{job.text()} {tools} result={result} retired={run.retired} traps={run.traps}"
            print(line, flush=True)
            if run.result != "pass":
                print(f"{line}\n{excerpt(run.log)}", file=sys.stderr)
    end = totals(jobs, runs, fixed, minimum=not partial)
    print("\n".join(end))
    return 1 if any(line.startswith("BAD") for line in end) else 0


if __name__ == "__main__":
    sys.exit(main())

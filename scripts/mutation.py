"""Run mutants of the in-order core and check that a named test finds each one.

A mutant is a copy of rtl/ with one deliberate error (tb/harness/tests/mutants.py and
tb/mutation/mutants_more.py). For each there is one of:

  a test     a program and what stops it: a mismatch with Spike, an assertion, an error of the
             memory model, or an exit code of a program that checks itself. The run must end in
             exactly this way. For an error that no program can show, but that is wrong for the
             block: the unit test of the block. A mutant can have several tests.
  a reason   why no program can tell the mutant from the core (EQUIVALENT), or why the missing
             test is accepted (GAPS). Then every directed program, every riscv-test that
             applies and one random program of each profile, with every kind of memory delays,
             must pass on the mutant, and so must the unit test of its block if there is one.
             If one finds it, the reason is wrong, and the mutant gets that test instead.

A mutant with neither or both is an error. So is a test that does not pass on the correct
core, because it would find every mutant. The rows of verification plan section 3.11 name
the plan rows whose tests must find a mutant (ROWS); each of them has to.

Prints one line for each mutant and test, then the reasons and the totals. There are no
dates or paths in it, so the report can be made again and compared. Exits 1 if anything is
not as listed. The longest run is printed to stderr, with the limit for one run (TIMEOUT_S).
At most --jobs builds or simulations run at a time (default 2).

  --only NAME ...  only these mutants, for a new one; not for the report
  --report         refuse to run if a source has changes

Usage (after `source scripts/tool_env.sh`):
    python scripts/mutation.py [--only NAME ...]
    python scripts/mutation.py --report > reports/mutation_inorder.txt
"""

import argparse
import os
import subprocess
import sys
import time
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, replace
from importlib import import_module, util
from itertools import product
from pathlib import Path
from typing import NamedTuple

import random_programs
from core_programs import BUILD as RISCV_TESTS
from core_programs import DIRECTED_BUILD, LIST, read_list
from harness_util import DIRECTED, PROFILES, ROOT, random_state
from random_programs import Job, compile_program, output

sys.path.insert(0, str(ROOT / "tb" / "mutation"))
import mutants
from mutants import Mutant
from mutants_more import EQUIVALENT, GAPS, MORE, MORE_CAUGHT, ROWS, Row

BUILD = ROOT / "build" / "mutation"
CORE = ROOT / "build" / "harness" / "inorder" / "Vtb"
CORE_NO_RVFI = ROOT / "build" / "harness" / "inorder-norvfi" / "Vtb"
SOURCES = (
    "rtl",
    "tb/harness",
    "tb/sva",
    "tb/mutation",
    "tb/random",
    "tb/unit",
    "sw/directed",
    "sw/common",
    "third_party/riscv-tests",
)
RANDOM = tuple(f"random-{profile}" for profile in random_programs.PROFILES)  # seed 1
MAX_CYCLES = 5_000_000
# For a simulation that hangs. A mutant may also run until the cycle limit, which has to come
# first: it takes 15 s with 2 jobs on the development machine.
TIMEOUT_S = 110
STATUS = {0: "pass", 1: "fail", 2: "timeout", 3: "error", 4: "mismatch", 5: "assertion"}


@dataclass(frozen=True)
class Kill:
    mutant: str
    program: str
    status: str
    message: str
    delays: str = "default"

    @property
    def unit(self) -> str:
        """The folder of tb/unit, or "" for a program."""
        return self.program.removeprefix("unit:") if self.program.startswith("unit:") else ""


@dataclass
class Run:
    status: str
    log: str
    seconds: float = 0.0


def all_kills() -> list[Kill]:
    listed = [(*c, mutants.DELAYS.get(c[:2], "default")) for c in mutants.CAUGHT]
    return [Kill(*c) for c in [*listed, *MORE_CAUGHT]]


# ------------------------------------------------------------------------ lists


def check_lists(
    names: list[str],
    kills: list[Kill],
    equivalent: dict[str, str],
    gaps: dict[str, str],
    rows: dict[str, Row],
) -> list[str]:
    """What is wrong with the lists themselves."""
    errors = [f"{n}: listed twice" for n in sorted({n for n in names if names.count(n) > 1})]
    killed = {k.mutant for k in kills}
    for group in (
        killed,
        equivalent.keys(),
        gaps.keys(),
        {n for r in rows.values() for n in r.mutants},
    ):
        errors += [f"{n}: no such mutant" for n in sorted(group - set(names))]
    for name in names:
        listed = [name in killed, name in equivalent, name in gaps]
        if sum(listed) != 1:
            errors.append(f"{name}: needs a test, or a reason why there is none, and not both")
    errors += [f"{n}: the reason is empty" for n, r in (equivalent | gaps).items() if not r.strip()]
    for row, wanted in rows.items():
        if not wanted.mutants or not wanted.tests:
            errors.append(f"{row}: no mutants or no tests")
        for name, (plan_row, programs) in product(wanted.mutants, wanted.tests.items()):
            if not any(k.mutant == name and k.program in programs for k in kills):
                errors.append(f"{row}: no test of {plan_row} for {name}")
    return errors


# ------------------------------------------------------------------------- runs


def build_core() -> None:
    jobs = f"JOBS={os.environ['JOBS']}"
    make = ["make", "-s", "-C", str(ROOT / "tb/harness"), jobs, str(CORE), str(CORE_NO_RVFI)]
    subprocess.run(make, check=True, stdout=sys.stderr)


def build_programs() -> dict[str, Path]:
    """Every program that a mutant can run, by name."""
    for folder in (LIST.parent, ROOT / "sw" / "directed"):
        subprocess.run(["make", "-s", "-C", str(folder), "all"], check=True, stdout=sys.stderr)
    hello = BUILD / "hello"
    make = ["make", "-s", "-C", str(ROOT / "sw/hello"), f"BUILD={hello}", "EXIT_CODE=0"]
    subprocess.run(make, check=True, stdout=sys.stderr)
    elfs = {"hello0": hello / "hello.elf"} | {p: DIRECTED_BUILD / f"{p}.elf" for p in DIRECTED}
    for (suite, test), (core, _, _) in read_list(LIST.read_text()).items():
        if core == "yes":
            elfs[f"{suite}-p-{test}"] = RISCV_TESTS / f"{suite}-p-{test}.elf"
    for name in RANDOM:
        folder = BUILD / name
        folder.mkdir(parents=True, exist_ok=True)
        job = Job(name.removeprefix("random-"), 1, "default")
        elfs[name] = compile_program(job, folder)
    return elfs


def simulate(vtb: Path, elf: Path, delays: str, rvfi: bool = True) -> Run:
    options = [*PROFILES[delays], "--max-cycles", MAX_CYCLES, *([] if rvfi else ["--no-cosim"])]
    start = time.monotonic()
    try:
        r = subprocess.run(
            [str(c) for c in [vtb, *options, elf, *random_state(1)]],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Run("no result", "", time.monotonic() - start)
    status = STATUS.get(r.returncode, f"status {r.returncode}")
    return Run(status, r.stdout + r.stderr, time.monotonic() - start)


class UnitTest(NamedTuple):
    folder: str  # in tb/unit
    block: str  # its name in the test file of the folder
    cocotb_tests: str
    only: str | None = None  # the test of this block, if the module has others


# The unit test of each block that has one, by the file of the block.
UNIT_TESTS = {
    "common/alu.sv": UnitTest("alu", "ALU", "cocotb_alu"),
    "common/branch_compare.sv": UnitTest(
        "alu", "BRANCH", "cocotb_branch_compare", "branch_compare_matches"
    ),
    "common/decoder.sv": UnitTest("decoder", "DECODER", "cocotb_decoder"),
    "common/load_align.sv": UnitTest("mem_align", "LOAD", "cocotb_load_align"),
    "common/muldiv.sv": UnitTest("muldiv", "MULDIV", "cocotb_muldiv"),
    "common/pma_check.sv": UnitTest("pma_check", "TWO_REGIONS", "cocotb_pma_check"),
    "common/store_align.sv": UnitTest("mem_align", "STORE", "cocotb_store_align"),
    "inorder/fetch_unit.sv": UnitTest("fetch_unit", "FETCH", "cocotb_fetch_unit"),
    "inorder/regfile.sv": UnitTest("regfile", "REGFILE", "cocotb_regfile"),
    "priv/csr_file.sv": UnitTest("csr_file", "CSR_FILE", "cocotb_csr_file"),
    "soc/board_output.sv": UnitTest("board_output", "OUTPUT", "cocotb_board_output"),
    "soc/de10lite_top.sv": UnitTest("de10lite_top", "BOARD", "cocotb_de10lite_top"),
    "soc/soc_ram.sv": UnitTest("soc_ram", "SMALL", "cocotb_soc_ram"),
    "soc/uart.sv": UnitTest("uart", "UART", "cocotb_uart"),
}


def run_unit_test(file: str, mutant: Mutant | None) -> Run:
    """The unit test of the block in this file, with the error of the mutant or without one."""
    os.dup2(2, 1)  # this process has no other output, and the report is on stdout
    os.environ["JOBS"] = "1"  # one compiler, because several of these run at a time
    # Makes the folders of tb/unit importable, here and in the simulator.
    spec = util.spec_from_file_location("unit_conftest", ROOT / "tb" / "unit" / "conftest.py")
    spec.loader.exec_module(util.module_from_spec(spec))
    unit_util = import_module("unit_util")
    test = UNIT_TESTS[file]
    block = getattr(import_module(f"test_{test.folder}"), test.block)
    if mutant:
        error = unit_util.RtlError(mutant.name, f"rtl/{mutant.file}", mutant.old, mutant.new)
        block = replace(block, error=error)
    try:
        unit_util.run_block(block, test.cocotb_tests, test.only)
    except unit_util.UnitTestError as e:
        return Run("fail", str(e))
    except unit_util.BuildError as e:
        return Run("not built", str(e))
    return Run("pass", "")


def evidence(kill: Kill, run: Run) -> tuple[str, str]:
    """The line of the output that shows the error, or what is wrong with the run."""
    if run.status != kill.status:
        return "", f"ended with '{run.status}', expected '{kill.status}'"
    for line in run.log.splitlines():
        if kill.message in line and (kill.message or "Error" in line):
            # Without the place in the source and in the hierarchy, or the time.
            if "Assertion failed" in line:
                line = line.split("Assertion failed in ", 1)[1].split(": ", 1)[1]
            return line.split("Error: ", 1)[-1].removeprefix("harness:").strip(), ""
    return "", f"ended with '{run.status}', but without '{kill.message}'"


def unit_survivors(mutants: Iterable[Mutant], pool: ProcessPoolExecutor) -> list[str]:
    """Unit tests that find a mutant which is listed with a reason."""
    waiting = {
        m.name: (UNIT_TESTS[m.file].folder, pool.submit(run_unit_test, m.file, m))
        for m in mutants
        if m.file in UNIT_TESTS
    }
    return [
        f"{name}: the reason is wrong, unit:{folder} ends with '{run.result().status}'"
        for name, (folder, run) in waiting.items()
        if run.result().status != "pass"
    ]


def survivors(
    names: Iterable[str], vtbs: dict[str, Path], elfs: dict[str, Path], pool: ThreadPoolExecutor
) -> tuple[list[str], list[Run]]:
    """Programs that find a mutant which is listed with a reason, and all the runs."""
    jobs = [j for j in product(names, sorted(elfs), PROFILES)]
    runs = list(pool.map(lambda j: simulate(vtbs[j[0]], elfs[j[1]], j[2]), jobs))
    return [
        f"{name}: the reason is wrong, {program} ({delays}) ends with '{run.status}'"
        for (name, program, delays), run in zip(jobs, runs, strict=True)
        if run.status != "pass"
    ], runs


# ---------------------------------------------------------------------- report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", nargs="+", default=[], metavar="NAME")
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "2")))
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.report and args.only:
        ap.error("--report runs every mutant")
    header = []
    if args.report:
        changes = output("git", "status", "--porcelain", "--", *SOURCES)
        if changes:
            sys.exit(f"mutation: changes that are not committed:\n{changes}")
        header = [f"# {p}: {output('git', 'rev-parse', f'HEAD:{p}')}" for p in SOURCES]

    known: list[Mutant] = [*mutants.MUTANTS, *MORE]
    kills = all_kills()
    errors = check_lists([m.name for m in known], kills, EQUIVALENT, GAPS, ROWS)
    if errors:
        print("\n".join(f"BAD: {e}" for e in errors))
        return 1
    chosen = [m for m in known if not args.only or m.name in args.only]
    kills = [k for k in kills if k.mutant in {m.name for m in chosen}]

    os.environ["JOBS"] = str(args.jobs)  # for the builds
    build_core()
    mutants.build_all(chosen)
    elfs = build_programs()

    # Builds as well, so before the programs.
    unit_kills = [k for k in kills if k.unit]
    kills = [k for k in kills if not k.unit]
    by_name = {m.name: m for m in chosen}
    with_reason = [m for m in chosen if m.name in EQUIVALENT or m.name in GAPS]
    with ProcessPoolExecutor(max_workers=max(1, args.jobs), max_tasks_per_child=1) as pool:
        files = {by_name[k.mutant].file for k in unit_kills} | {m.file for m in with_reason}
        unit_good = {
            f: pool.submit(run_unit_test, f, None) for f in sorted(files & set(UNIT_TESTS))
        }
        unit_runs = [
            pool.submit(run_unit_test, by_name[k.mutant].file, by_name[k.mutant])
            for k in unit_kills
        ]
        errors += unit_survivors(with_reason, pool)
        for file, run in unit_good.items():
            if run.result().status != "pass":
                errors.append(f"unit:{UNIT_TESTS[file].folder} does not pass on the correct block")
        unit_runs = [run.result() for run in unit_runs]

    vtbs = {m.name: m.vtb for m in chosen}
    rvfi = {m.name: m.rvfi for m in chosen}
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        # The same runs on the correct core.
        good = sorted({(k.program, k.delays, rvfi[k.mutant]) for k in kills})
        on_core = list(
            pool.map(
                lambda j: simulate(CORE if j[2] else CORE_NO_RVFI, elfs[j[0]], j[1], j[2]), good
            )
        )
        for (program, delays, _), run in zip(good, on_core, strict=True):
            if run.status != "pass":
                errors.append(f"{program} ({delays}) ends with '{run.status}' on the correct core")
        runs = list(
            pool.map(
                lambda k: simulate(vtbs[k.mutant], elfs[k.program], k.delays, rvfi[k.mutant]), kills
            )
        )
        found_by, more_runs = survivors([m.name for m in with_reason], vtbs, elfs, pool)
        errors += found_by
    longest = max((run.seconds for run in [*on_core, *runs, *more_runs]), default=0.0)
    print(f"mutation: longest run {longest:.1f} s, limit {TIMEOUT_S} s", file=sys.stderr)

    lines: dict[str, list[str]] = {}
    for kill, run in zip(kills + unit_kills, runs + unit_runs, strict=True):
        text, problem = evidence(kill, run)
        if problem:
            errors.append(f"{kill.mutant}: {kill.program} ({kill.delays}) {problem}")
        lines.setdefault(kill.mutant, []).append(
            f"{kill.mutant:<46}{kill.program:<22}{'-' if kill.unit else kill.delays:<10}"
            f"{run.status:<11}{text or problem}"
        )

    print("# Mutants of the in-order core.", end="")
    print(" Generated by scripts/mutation.py; do not edit." if args.report else "")
    print("\n".join(header), end="\n" if header else "")
    print("# Each line: the mutant, a program that finds it, its memory delays, how the run ends,")
    print("# and the first line that shows the error. Every program passes on the correct core.")
    print(f"{'mutant':<46}{'program':<22}{'delays':<10}{'ends with':<11}shown by")
    in_rows = {n for r in ROWS.values() for n in r.mutants}
    for row, wanted in ROWS.items():
        tests = ", ".join(f"{r} ({' or '.join(p)})" for r, p in wanted.tests.items())
        print(f"\n## {row}: {wanted.title}. Must be found by {tests}")
        for name in wanted.mutants:
            print("\n".join(lines.get(name, [])), end="\n" if name in lines else "")
    print("\n## Other mutants")
    for m in chosen:
        if m.name in lines and m.name not in in_rows:
            print("\n".join(lines[m.name]))
    for title, group in (("No program can find these", EQUIVALENT), ("Gaps", GAPS)):
        print(f"\n## {title}{'' if group else ': none'}")
        for name in (n for n in vtbs if n in group):
            unit = UNIT_TESTS.get(by_name[name].file)
            print(f"{name}\n    {group[name]}")
            print(f"    Unit test of the block: {f'tb/unit/{unit.folder}' if unit else 'none'}")
    rtl = ROOT / "rtl"
    files = (f.relative_to(rtl) for f in sorted(rtl.rglob("*.sv")))
    per_file = {str(f): 0 for f in files if f.parts[0] != "soc"}
    for m in chosen:
        per_file[m.file] += 1
    print("\n# mutants by file: " + ", ".join(f"{f} {n}" for f, n in per_file.items()))
    print("# The errors in rtl/soc are in tb/unit and tb/soc/tests, and run with those tests.")
    if with_reason:
        n = sum(m.file in UNIT_TESTS for m in with_reason)
        print(
            f"# {len(with_reason)} mutants with a reason ran {len(elfs)} programs with "
            f"{len(PROFILES)} kinds of delays each, and {n} unit tests."
        )
    found = len(vtbs) - len(with_reason)
    print(
        f"# {len(vtbs)} mutants: {found} with a test, {sum(n in EQUIVALENT for n in vtbs)} that no "
        f"program can find, {sum(n in GAPS for n in vtbs)} gaps. {len(errors)} errors."
    )
    for error in errors:
        print(f"BAD: {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

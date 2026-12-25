"""Run the ACT4 compliance tests on the core in lockstep with Spike.

scripts/build_act4_tests.sh makes the tests. Each compares its own results with the values that the
Sail model computed, and says at the end whether all of them were equal. Every test runs with the
three kinds of memory delays. A run passes when the test says that it passed, it exits with code 0,
every packet was compared with Spike, and no assertion failed.

tb/act4/tests.txt lists what has to exist. The script fails if a test of the list is missing, if
there is a test that is not in the list, if a test that compares nothing on this core is not marked
so, or if the tests were not built from the current configuration.

The report has a line per test: the result for each kind of delays, the instructions compared with
Spike in the first run, and how many values the test compares with those of Sail. Values other than
zero are counted apart, because the suite compares "value AND 0" for registers that may hold
anything. There are no dates or paths in the output, so the report can be made again and compared.

  --alone          turn Spike off: only the test itself decides
  --suite NAME     only this suite (may be repeated)
  --delays NAME    only this kind of memory delays
  --harness PATH   another harness build, for example one with a mutant
  --tests FOLDER   another folder of tests
  --list FILE      another list
  --report         refuse to run if a source has changes, and build the harness first

Usage (after `source scripts/tool_env.sh`, `scripts/build_act4_tests.sh` and `make -C tb/harness`):
    python scripts/act4_compliance.py [options]
    python scripts/act4_compliance.py --report > reports/act4_inorder.txt
"""

import argparse
import os
import re
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tb" / "harness" / "tests"))
from harness_util import PROFILES as DELAYS
from harness_util import ROOT
from random_programs import HARNESS, STATUS, TIMEOUT_S, output, simulate

TESTS = ROOT / "build" / "act4" / "tests"
LIST = ROOT / "tb" / "act4" / "tests.txt"
# What a run depends on, apart from the tools. The tests themselves are identified by their key.
SOURCES = ("rtl", "tb/harness", "tb/act4/config", "tb/act4/tests.txt")
KINDS = {"run": 3, "empty": 3, "not-built": 4, "not-applicable": 3}  # least number of words
SEED = 1
MAX_CYCLES = 1_500_000  # without Spike; the longest test takes about half of it
EMPTY_WORD = 0xDEADBEEF  # the framework fills the signature with it
MARKER = 0x6F5CA309  # first and last word of a signature


@dataclass
class Expected:
    """tb/act4/tests.txt. Suites are in the order of the file."""

    run: dict[str, str] = field(default_factory=dict)  # test: suite
    empty: set[str] = field(default_factory=set)
    not_built: dict[str, tuple[str, str]] = field(default_factory=dict)  # test: suite, reason
    not_applicable: list[tuple[str, str]] = field(default_factory=list)  # suite, reason


def read_list(text: str) -> Expected:
    expected = Expected()
    seen = set()
    for line in text.splitlines():
        words = line.split("#")[0].split()
        if not words:
            continue
        kind = words[0]
        name = words[1] if kind == "not-applicable" else words[min(2, len(words) - 1)]
        if kind not in KINDS or len(words) < KINDS[kind] or name in seen:
            sys.exit(f"act4_compliance: wrong line, or a test listed twice: {line}")
        seen.add(name)
        if kind == "not-applicable":
            expected.not_applicable.append((name, " ".join(words[2:])))
        elif kind == "not-built":
            expected.not_built[name] = (words[1], " ".join(words[3:]))
        else:
            expected.run[name] = words[1]
            if kind == "empty":
                expected.empty.add(name)
    return expected


def compare_list(expected: Expected, folder: Path) -> list[str]:
    """Differences between the list and the tests in the folder."""
    bad = []
    found = {elf.stem: elf.parent.name for elf in folder.glob("*/*.elf")}
    for name, suite in expected.run.items():
        if found.get(name) != suite:
            bad.append(f"missing: {suite} {name} is in the list, but was not built")
    for name, suite in found.items():
        if expected.run.get(name) != suite:
            bad.append(f"extra: {suite} {name} was built, but is not in the list")
    left_out = {}
    for line in (folder / "selection.txt").read_text().splitlines():
        kind, suite, name, *reason = line.split()
        if kind == "not-built":
            left_out[name] = (suite, " ".join(reason))
    for name in sorted(left_out.keys() | expected.not_built.keys()):
        now, listed = left_out.get(name), expected.not_built.get(name)
        if now != listed:
            bad.append(f"left out: {name} needs {now} in the build, {listed} in the list")
    return bad


# ------------------------------------------------------------------- signatures


def symbols(elf: bytes) -> tuple[dict[str, int], list[tuple[int, int, int]]]:
    """The symbols of an RV32 ELF file, and its sections with contents: address, offset, size."""
    if elf[:6] != b"\x7fELF\x01\x01":
        sys.exit("act4_compliance: not a 32-bit little-endian ELF file")
    offset, size, count = *struct.unpack_from("<I", elf, 32), *struct.unpack_from("<HH", elf, 46)
    sections = [struct.unpack_from("<10I", elf, offset + i * size) for i in range(count)]
    names = {}
    for _, kind, _, _, start, length, link, *_ in sections:
        if kind != 2:  # SHT_SYMTAB
            continue
        strings = sections[link][4]
        for at in range(start, start + length, 16):
            name, value = struct.unpack_from("<II", elf, at)
            end = elf.index(b"\0", strings + name)
            names[elf[strings + name : end].decode()] = value
    return names, [(s[3], s[4], s[5]) for s in sections if s[1] == 1 and s[3]]


def signature(elf: bytes) -> list[int]:
    """File offsets of the words of a test that can hold a value of Sail.

    These are the results of the test and what its trap handler records. The markers around them,
    the two offsets that the framework checks at the end, and the padding are not among them.
    """
    names, sections = symbols(elf)
    begin, end = names["begin_signature"], names["end_signature"]
    for address, offset, size in sections:
        if address <= begin and end <= address + size:
            # The end marker is followed by up to three words of padding. The framework's own symbol
            # for it is on the last word, padding or not.
            last = end - 4
            while struct.unpack_from("<I", elf, offset + last - address)[0] != MARKER:
                last -= 4
                if last < end - 16:
                    sys.exit("act4_compliance: a test has no marker at the end of its signature")
            results = range(begin + 4, names["final_sig_offset"] - 4, 4)
            traps = range(names["trap_sigptr"], last, 4)
            return [offset + at - address for at in (*results, *traps)]
    sys.exit("act4_compliance: a test has no signature")


def expected_values(elf: bytes) -> list[int]:
    """The values of Sail that a test compares with. A result equal to the filler is not counted."""
    words = [struct.unpack_from("<I", elf, at)[0] for at in signature(elf)]
    return [w for w in words if w != EMPTY_WORD]


# ------------------------------------------------------------------------ runs


@dataclass
class Run:
    result: str
    retired: int = 0
    log: str = ""


def own_verdict(log: str, name: str) -> str | None:
    """What the test says about itself, or None if it does not say exactly one thing."""
    said = re.findall(r'^RVCP-SUMMARY: TEST (\w+) - Test File "(.*)"$', log, re.MULTILINE)
    return said[0][0] if len(said) == 1 and said[0][1] == f"{name}.S" else None


def run_test(harness: Path, elf: Path, delays: str, alone: bool) -> Run:
    if alone:
        cmd = [
            harness,
            "--no-cosim",
            "--seed",
            SEED,
            "--max-cycles",
            MAX_CYCLES,
            *DELAYS[delays],
            elf,
        ]
        try:
            r = subprocess.run(
                [str(c) for c in cmd],
                capture_output=True,
                text=True,
                timeout=TIMEOUT_S,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return Run("NO RESULT")
        log = r.stdout + r.stderr
        run = Run(STATUS.get(r.returncode, f"STATUS {r.returncode}"), log=log)
    else:
        with_spike = simulate(harness, elf, SEED, delays)
        run = Run(with_spike.result, with_spike.retired, with_spike.log)
    if run.result == "pass" and own_verdict(run.log, elf.stem) != "PASSED":
        run.result = "NO VERDICT"
    return run


def excerpt(log: str) -> str:
    """The end of the output, without the many lines about synced values."""
    lines = [x for x in log.splitlines() if x.strip() and not x.startswith("harness: SYNC ")]
    return "\n".join(lines[-40:])


def built_from(folder: Path) -> list[str]:
    """The lines of built.txt. Tests of another configuration are an error."""
    if not (folder / "built.txt").exists():
        sys.exit("act4_compliance: no tests, run scripts/build_act4_tests.sh")
    lines = (folder / "built.txt").read_text().splitlines()
    key = output(ROOT / "scripts" / "build_act4_tests.sh", "--key")
    if lines[0] != f"key: {key}":
        sys.exit(f"act4_compliance: the tests have {lines[0]}, not {key}: build them again")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--alone", action="store_true")
    ap.add_argument("--suite", action="append", metavar="NAME")
    ap.add_argument("--delays", choices=DELAYS)
    ap.add_argument("--harness", type=Path, default=HARNESS)
    ap.add_argument("--tests", type=Path, default=TESTS, metavar="FOLDER")
    ap.add_argument("--list", type=Path, default=LIST, metavar="FILE")
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "2")))
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    whole = (args.harness, args.tests, args.list) == (HARNESS, TESTS, LIST)
    if args.report and (args.alone or args.suite or args.delays or not whole):
        ap.error("--report runs every test of the list on the core, and nothing else")
    built = built_from(args.tests)
    expected = read_list(args.list.read_text())
    suites = list(dict.fromkeys(expected.run.values()))
    if set(args.suite or []) - set(suites):
        ap.error(f"the suites are {', '.join(suites)}")
    if args.report:
        changed = output("git", "status", "--porcelain", "--", *SOURCES)
        if changed:
            sys.exit(f"act4_compliance: changes that are not committed:\n{changed}")
        make = ["make", "-s", "-C", str(ROOT / "tb/harness"), "JOBS=2", str(HARNESS)]
        subprocess.run(make, check=True, stdout=sys.stderr)

    print("# ACT4 compliance tests on the in-order core", end="")
    print(", without Spike." if args.alone else " in lockstep with Spike.", end="")
    print(" Generated by scripts/act4_compliance.py; do not edit." if args.report else "")
    if args.report:
        for path in SOURCES:
            print(f"# {path}: {output('git', 'rev-parse', f'HEAD:{path}')}")
        print("\n".join(f"# {line}" for line in built))
    print(
        "# instructions: retired and compared with Spike, in the run with the first kind of delays."
    )
    print("# values: compared by the test itself with those of Sail. nonzero: how many are not 0.")

    kinds = [args.delays] if args.delays else list(DELAYS)
    bad = compare_list(expected, args.tests)
    names = [n for n, s in expected.run.items() if not args.suite or s in args.suite]
    names = [n for n in names if (args.tests / expected.run[n] / f"{n}.elf").exists()]
    totals = {s: [0, 0, 0, 0] for s in suites}  # tests, passing, values, not zero
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        waiting = [
            [
                pool.submit(
                    run_test, args.harness, args.tests / expected.run[n] / f"{n}.elf", d, args.alone
                )
                for d in kinds
            ]
            for n in names
        ]
        suite = ""
        for name, futures in zip(names, waiting, strict=True):
            if expected.run[name] != suite:
                suite = expected.run[name]
                heads = " ".join(f"{d:<10}" for d in kinds)
                print(f"\n## {suite}\n{'test':<30} {heads} instructions values nonzero")
            runs = [f.result() for f in futures]
            words = expected_values((args.tests / suite / f"{name}.elf").read_bytes())
            values, not_zero = len(words), len(words) - words.count(0)
            results = " ".join(f"{r.result.replace(' ', '-'):<10}" for r in runs)
            note = " compares nothing on this core" if name in expected.empty else ""
            print(
                f"{name:<30} {results} {runs[0].retired:>12} {values:>6} {not_zero:>7}{note}",
                flush=True,
            )
            good = all(r.result == "pass" for r in runs)
            for number, more in enumerate((1, good, values, not_zero)):
                totals[suite][number] += more
            if not good:
                bad.append(f"{suite} {name} does not pass")
                log = next(r.log for r in runs if r.result != "pass")
                print(f"{suite} {name}\n{excerpt(log)}", file=sys.stderr)
            if (values == 0) != (name in expected.empty):
                bad.append(f"{suite} {name} compares {values} values, and the list says otherwise")

    print("\n## not built: the core does not have the extension")
    for name, (suite, reason) in expected.not_built.items():
        print(f"{suite:<10} {name:<30} {reason}")
    print("\n## suites that do not apply")
    for suite, reason in expected.not_applicable:
        print(f"{suite}: {reason}")
    print()
    for suite, (tests, passing, values, not_zero) in totals.items():
        if tests:
            print(f"# {suite}: {tests} tests, {passing} pass, {values} values, {not_zero} not zero")
    tests, passing = (sum(t[i] for t in totals.values()) for i in (0, 1))
    print(
        f"# total: {tests} tests x {len(kinds)} kinds of delays, "
        f"{passing} pass, {tests - passing} do not"
    )
    if not tests:
        bad.append("no test ran")
    print("\n".join(f"BAD: {line}" for line in bad), end="\n" if bad else "")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

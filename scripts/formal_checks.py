"""Run riscv-formal on the in-order core, and show that every check can fail.

The checks and their depths are in tb/formal/checks.cfg; tb/formal/check_list.py
says which checks there must be, which mutant each one has to find, and which
assertions of a check cannot be reached. For every check there are three runs of
SymbiYosys (docs/spec.md, section 12.1):

  proof    the check on the core, with the values that it does not depend on left free
           (CUTS in the list). It must pass.
  reach    the depth guard. Every assertion of the check becomes a cover
           statement and must be reached at the depth of the proof, in a trace in
           which the slow paths of the memories came before. An assertion that
           is not reached was not tested by the proof.
  mutant   the check on a core with one error, at the same depth. It must fail in an
           assertion of the check.

The patches in tb/formal/patches correct faults in riscv-formal's own checks. They are
applied to a copy, never to the submodule, and a patch that does not apply exactly ends
the run.

The cover check of the wrapper has only cover statements: its proof is that all are
reached, and its mutant that one is not.

ALSO_FINDS lists further mutants, which a check has to find in the same way. GAPS lists
mutants that no check finds. The checks closest to such an error run on it and
are reported as "not-found"; one that does find it is an error, because the list is
then out of date.

A timeout, an error of a tool, a missing result, a check that is not in the list
and a listed check that does not exist are all failures. Prints one line per
check and the totals, and exits 1 if anything is wrong. The times are wall clock
seconds. With --report the first lines name the git tree of rtl/, the other sources
and the tools; the sources must have no changes that are not committed.
--share K/N runs every Nth check, starting with the Kth, so that N machines can divide the
work. --check-report compares these lines of a report with the present state and requires a
good row for every check.

Usage (after `source scripts/tool_env.sh`):
    python scripts/formal_checks.py [--jobs N] [--parts PART ...] [--share K/N] [CHECK ...]
    python scripts/formal_checks.py --report > reports/formal_inorder.txt
    python scripts/formal_checks.py --check-report reports/formal_inorder.txt
"""

import argparse
import fcntl
import fnmatch
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tb" / "formal"))
from check_list import ALSO_FINDS, CHECKS, CUTS, GAPS, MUTANTS, NOT_REACHED, SLOW_PATH_BY

ROOT = Path(__file__).resolve().parent.parent
FORMAL = ROOT / "tb" / "formal"
PATCHES = FORMAL / "patches"
RISCV_FORMAL = ROOT / "third_party" / "riscv-formal"
BUILD = ROOT / "build" / "formal"
CORE = "inorder"
PARTS = ("proof", "reach", "mutant")
TIMEOUT_S = 900
SOURCES = (
    "tb/formal/check_list.py",
    "tb/formal/checks.cfg",
    "tb/formal/patches",
    "tb/formal/pma_map.sv",
    "tb/formal/wrapper.sv",
    "scripts/formal_checks.py",
)


@dataclass
class Result:
    ok: bool
    text: str
    seconds: int = 0
    log: str = ""
    hits: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ generation


def apply_patches(folder: Path, patches: Path) -> None:
    """Apply every patch to the copy of riscv-formal in folder. Each must fit exactly."""
    for file in sorted(patches.glob("*.patch")):
        r = subprocess.run(
            ["patch", "-p1", "--batch", "--forward", "--fuzz=0", f"--input={file}"],
            cwd=folder,
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            sys.exit(f"formal_checks: {file.name} does not apply to riscv-formal:\n{r.stdout}")


def make_base(
    name: str, config: Path, rtl: Path, formal: Path = FORMAL, patches: Path = PATCHES
) -> Path:
    """Generate the checks for the RTL in a folder of their own; return that folder.

    riscv-formal's generator writes next to the core's configuration, and expects
    its own files two levels up. A patched copy of the checks and a link give it that
    without a change to the submodule.
    """
    base = BUILD / name
    shutil.rmtree(base, ignore_errors=True)
    core = base / "cores" / CORE
    core.mkdir(parents=True)
    shutil.copytree(RISCV_FORMAL / "checks", base / "checks")
    apply_patches(base, patches)
    (base / "insns").symlink_to(RISCV_FORMAL / "insns")
    (core / "formal").symlink_to(formal)
    shutil.copy(config, core / "checks.cfg")
    # The package first: slang reads the files in this order.
    files = sorted(rtl.rglob("*.sv"), key=lambda f: (f.name != "core_pkg.sv", str(f)))
    (core / "rtl.f").write_text("".join(f"{f}\n" for f in files))
    generator = [sys.executable, "-B", str(base / "checks" / "genchecks.py")]
    subprocess.run(generator, cwd=core, check=True, stdout=subprocess.DEVNULL)
    return core / "checks"


def make_mutant(name: str) -> Path:
    """A copy of rtl/ with the mutant's change. The changed text must occur once."""
    mutant = MUTANTS[name]
    rtl = BUILD / "mutants" / name
    shutil.rmtree(rtl, ignore_errors=True)
    shutil.copytree(ROOT / "rtl", rtl)
    file = rtl / mutant.file
    text = file.read_text()
    if text.count(mutant.old) != 1:
        sys.exit(f"formal_checks: {name}: text occurs {text.count(mutant.old)} times, not once")
    file.write_text(text.replace(mutant.old, mutant.new))
    return rtl


def cycles(sby: str) -> dict[str, int]:
    """Start, trigger and check cycle of a generated check."""
    found = re.findall(
        r"^`define RISCV_FORMAL_(RESET|TRIG|CHECK)_CYCLES? (\d+)$", sby, re.MULTILINE
    )
    return {kind.lower(): int(cycle) for kind, cycle in found}


def replace_once(text: str, old: str, new: str) -> str:
    """riscv-formal's generator must not change under us: old occurs exactly once."""
    if text.count(old) != 1:
        sys.exit(f"formal_checks: {old!r} occurs {text.count(old)} times in a generated check")
    return text.replace(old, new)


def proof_version(name: str, sby: str) -> str:
    """The check with the nets of CUTS free. Yosys must find every one of them."""
    if name == "cover":  # look at every cycle, so that the traces are short
        return re.sub(r"^skip \d+\n", "", sby, flags=re.MULTILINE)
    nets = CUTS.get(name)
    if not nets:
        return sby
    lines = "".join(f"select -assert-count 1 w:{n}\nselect -clear\n" for n in nets)
    lines += f"cutpoint {' '.join(f'w:{n}' for n in nets)}\n"
    prep = "prep -flatten"
    return replace_once(sby, prep, lines + prep)


def reach_version(name: str, sby: str) -> str:
    """The check with a cover statement in place of every assertion."""
    at = cycles(sby)
    kind = next((k for p, k in SLOW_PATH_BY.items() if fnmatch.fnmatch(name, p)), "check")
    sby = replace_once(sby, "mode bmc\n", "mode cover\n")
    sby = replace_once(
        sby,
        "chformal -early\n",
        "chformal -cover -remove\nchformal -assert -coverenable\n"
        "chformal -assert -remove\nchformal -early\n",
    )
    header = "[file defines.sv]\n"
    return replace_once(sby, header, f"{header}`define FORMAL_REACH_CYCLE {at[kind]}\n")


# ------------------------------------------------------------------------ runs


def run_sby(sby: Path) -> tuple[str, str, int]:
    """Status word of SymbiYosys ("PASS", "FAIL", ...), its log, and the seconds."""
    start = time.monotonic()
    folder = sby.with_suffix("")
    shutil.rmtree(folder, ignore_errors=True)
    # The exit status does not tell a failed proof from a passed one here, because the
    # generated checks expect both. The status file does.
    with subprocess.Popen(
        ["sby", "-f", sby.name],
        cwd=sby.parent,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    ) as process:
        try:
            log = process.communicate(timeout=TIMEOUT_S)[0]
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, 15)
            log = process.communicate()[0]
            return "TIMEOUT", log, round(time.monotonic() - start)
    status = folder / "status"
    word = status.read_text().split()[0] if status.exists() else "NO RESULT"
    return word, log, round(time.monotonic() - start)


def run_version(name: str, folder: Path, kind: str, change) -> tuple[str, str, int]:
    """Run the check after change(name, text) as folder/<name>.<kind>.sby."""
    sby = folder / f"{name}.{kind}.sby"
    sby.write_text(change(name, (folder / f"{name}.sby").read_text()))
    return run_sby(sby)


def lines_of(log: str, what: str) -> list[str]:
    """Places of the cover statements that were "Reached" or "Unreached".

    A place is file:line, or the name of a labelled statement of the wrapper.
    """
    found = re.findall(rf"\b{what} cover statement .*?rvfi_testbench: (\S+)", log)
    return sorted({re.sub(r"\.\d+-\d+\.\d+$", "", place) for place in found})


def failed_assertion(log: str) -> str:
    found = re.search(r"Assert failed in rvfi_testbench: (\S+?)\.\d+-\d+\.\d+", log)
    return found[1] if found else ""


def run_proof(name: str, folder: Path) -> Result:
    status, log, seconds = run_version(name, folder, "proof", proof_version)
    return Result(status == "PASS", status, seconds, log)


def run_reach(name: str, folder: Path) -> Result:
    status, log, seconds = run_version(name, folder, "reach", reach_version)
    reached, missed = lines_of(log, "Reached"), lines_of(log, "Unreached")
    # A statement in a loop has several copies; some of them may be out of reach.
    missed = [m for m in missed if m not in reached]
    listed = sorted(
        place
        for pattern, places in NOT_REACHED.items()
        if fnmatch.fnmatch(name, pattern)
        for place in places
    )
    if status not in ("PASS", "FAIL"):
        return Result(False, status, seconds, log)
    if missed != listed:
        wrong = [f"not reached: {m}" for m in missed if m not in listed]
        wrong += [f"listed, but reached or gone: {m}" for m in listed if m not in missed]
        return Result(False, "; ".join(wrong), seconds, log)
    if not reached and not listed:
        return Result(False, "no assertion found", seconds, log)
    return Result(True, f"{len(reached)}/{len(reached) + len(missed)}", seconds, log)


def run_mutant(name: str, folder: Path) -> Result:
    status, log, seconds = run_version(name, folder, "proof", proof_version)
    if name == "cover":
        missed = lines_of(log, "Unreached")
        return Result(status == "FAIL" and bool(missed), ", ".join(missed) or status, seconds, log)
    place = failed_assertion(log)
    return Result(status == "FAIL" and bool(place), place or status, seconds, log)


# ---------------------------------------------------------------------- report


def versions() -> list[str]:
    """What the results depend on: RTL, formal sources, riscv-formal and the tools.

    The sources must have no changes. Any error of git or a tool ends the script.
    """

    def out(*command: str) -> str:
        r = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)
        return r.stdout.strip()

    changes = out("git", "status", "--porcelain", "--", "rtl", str(RISCV_FORMAL), *SOURCES)
    if changes:
        sys.exit(f"formal_checks: changes that are not committed:\n{changes}")
    return [
        f"rtl tree: {out('git', 'rev-parse', 'HEAD:rtl')}",
        *(f"{source}: {out('git', 'rev-parse', f'HEAD:{source}')}" for source in SOURCES),
        f"riscv-formal: {out('git', '-C', str(RISCV_FORMAL), 'rev-parse', 'HEAD')}",
        f"yosys: {out('yosys', '-V')}",
        f"sby: {out('sby', '--version')}",
        f"boolector: {out('boolector', '--version')}",
    ]


def report_errors(report: str, expected_versions: list[str], depths: dict[str, str]) -> list[str]:
    """What is wrong with a committed report: stale, incomplete, or with a bad result."""
    errors = [
        f"not in the report: {v}" for v in expected_versions if f"# {v}" not in report.split("\n")
    ]
    rows = {}
    more: dict[str, list[tuple[str, str]]] = {"also": [], "gap": []}
    for line in report.splitlines():
        if line.startswith(("#", "check ")):
            continue
        if line.startswith(("also ", "gap ")):
            kind, name, depth, result, _, mutant = line.split(maxsplit=5)
            more[kind].append((name, mutant))
            good = r"rvfi_\w+\.sv:\d+" if kind == "also" else "not-found"
            if depth != depths.get(name) or not re.fullmatch(good, result):
                errors.append(f"{kind} {name} {mutant}: depth {depth}, {result}")
            continue
        name, *cells = line.split(maxsplit=7)
        if name in rows or name not in CHECKS:
            errors.append(f"unexpected row: {name}")
        rows[name] = cells
    for name, mutant in CHECKS.items():
        cells = rows.get(name)
        if cells is None:
            errors.append(f"no row for {name}")
            continue
        if len(cells) != 7:
            errors.append(f"{name}: {len(cells)} columns, not 7")
            continue
        depth, proof, _, reach, _, killed, rest = cells
        place = rest.split(maxsplit=1)[-1]
        good_reach = reach == "-" if name == "cover" else re.fullmatch(r"\d+/\d+", reach)
        if depth != depths[name]:
            errors.append(f"{name}: depth {depth}, now {depths[name]}")
        if proof != "PASS" or not good_reach:
            errors.append(f"{name}: proof {proof}, reach {reach}")
        if killed != mutant or not re.match(r"(rvfi_\w+\.sv:\d+|wrapper\.)", place):
            errors.append(f"{name}: mutant {killed}: {place}")
    for kind, listed in (("also", ALSO_FINDS), ("gap", GAPS)):
        if sorted(more[kind]) != sorted(listed):
            errors.append(f"{kind} in the report: {sorted(more[kind])}, listed: {sorted(listed)}")
    return errors


def depth_text(sby: str) -> str:
    at = cycles(sby)
    if "check" not in at:  # the cover check has only a depth
        return re.search(r"^depth (\d+)$", sby, re.MULTILINE)[1]
    return "/".join(str(at[k]) for k in ("reset", "trig", "check") if k in at)


def share(text: str) -> tuple[int, int]:
    """K/N with 1 <= K <= N."""
    found = re.fullmatch(r"(\d+)/(\d+)", text)
    if not found or not 1 <= int(found[1]) <= int(found[2]):
        raise argparse.ArgumentTypeError(f"{text!r} is not K/N with K from 1 to N")
    return int(found[1]), int(found[2])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("checks", nargs="*", help="names or patterns; default: every check")
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "2")))
    ap.add_argument("--parts", nargs="+", choices=PARTS, default=list(PARTS))
    ap.add_argument("--share", type=share, default=(1, 1), metavar="K/N")
    ap.add_argument("--config", type=Path, default=FORMAL / "checks.cfg")
    ap.add_argument("--rtl", type=Path, default=ROOT / "rtl", help="RTL of the proofs")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--check-report", type=Path, metavar="FILE", help="run nothing")
    args = ap.parse_args()
    if args.report and (args.checks or len(args.parts) < len(PARTS) or args.rtl != ROOT / "rtl"):
        ap.error("--report needs every check and every part on rtl/")
    if args.report and args.share != (1, 1):
        ap.error("--report needs every check, not a share")
    if args.report and args.config != FORMAL / "checks.cfg":
        ap.error("--report needs the committed configuration")
    sources = versions() if args.report or args.check_report else []

    # Two runs would delete each other's files.
    BUILD.mkdir(parents=True, exist_ok=True)
    lock = (BUILD / "lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("formal_checks: another run is using build/formal")

    folder = make_base("core", args.config, args.rtl)
    generated = {f.stem for f in folder.glob("*.sby")}
    if generated != set(CHECKS):
        print(f"formal_checks: not in the list: {sorted(generated - set(CHECKS))}")
        print(f"formal_checks: in the list, not generated: {sorted(set(CHECKS) - generated)}")
        return 1
    depths = {c: depth_text((folder / f"{c}.sby").read_text()) for c in CHECKS}
    if args.check_report:
        errors = report_errors(args.check_report.read_text(), sources, depths)
        print("\n".join(errors) or f"{len(CHECKS)} checks, all as required, for these versions")
        return 1 if errors else 0
    chosen = [c for c in CHECKS if any(fnmatch.fnmatch(c, p) for p in args.checks or ["*"])]
    if not chosen:
        ap.error("no check has such a name")
    first, step = args.share
    chosen = chosen[first - 1 :: step]
    if not chosen:
        ap.error("this share has no checks")

    mutant_folders = {}
    more = [
        (kind, check, mutant)
        for kind, pairs in (("also", ALSO_FINDS), ("gap", GAPS))
        for check, mutant in pairs
        if check in chosen and "mutant" in args.parts
    ]
    if "mutant" in args.parts:
        for mutant in sorted({CHECKS[c] for c in chosen} | {m for *_, m in more}):
            rtl = make_mutant(mutant)
            mutant_folders[mutant] = make_base(f"on_{mutant}", args.config, rtl)

    def start(pool: ThreadPoolExecutor, check: str, part: str):
        if part == "proof":
            return pool.submit(run_proof, check, folder)
        if part == "reach":
            return pool.submit(run_reach, check, folder)
        return pool.submit(run_mutant, check, mutant_folders[CHECKS[check]])

    print("# riscv-formal on the in-order core (docs/spec.md, section 12.1).", end="")
    print(" Generated by scripts/formal_checks.py; do not edit." if sources else "")
    for line in sources:
        print(f"# {line}")
    print("# depth: check cycle, or start/check or start/trigger/check. reach: assertions reached")
    print("# at that depth after the slow memory paths. Times are wall clock seconds.")
    print(
        f"{'check':<24}{'depth':<9}{'proof':<15}{'s':<5}{'reach':<11}{'s':<5}"
        f"{'mutant':<30}{'s':<5}mutant fails at"
    )
    bad = 0
    total = dict.fromkeys(PARTS, 0)
    begin = time.monotonic()
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        runs = {
            (check, part): start(pool, check, part)
            for check in chosen
            for part in args.parts
            if not (check == "cover" and part == "reach")  # it is one itself
        }
        more_runs = {
            (kind, check, mutant): pool.submit(
                run_mutant if kind == "also" else run_proof, check, mutant_folders[mutant]
            )
            for kind, check, mutant in more
        }
        for check in chosen:
            cells = {p: runs[check, p].result() for p in args.parts if (check, p) in runs}
            if "mutant" in cells and "proof" in cells and not cells["proof"].ok:
                # A check that also fails on the correct core has not found the mutant.
                cells["mutant"] = Result(False, "no proof", cells["mutant"].seconds)
            for part, r in cells.items():
                total[part] += r.seconds
                if not r.ok:
                    bad += 1
                    print(f"{check} {part}: {r.text}\n{r.log[-2500:]}", file=sys.stderr)

            def cell(part: str, cells: dict[str, Result] = cells) -> tuple[str, str]:
                r = cells.get(part)
                if r is None:
                    return "-", "-"
                return (r.text if r.ok else f"BAD({r.text})"), str(r.seconds)

            proof, reach, mutant = cell("proof"), cell("reach"), cell("mutant")
            print(
                f"{check:<24}{depths[check]:<9}{proof[0]:<14} {proof[1]:<5}{reach[0]:<10} "
                f"{reach[1]:<5}"
                f"{CHECKS[check]:<30}{mutant[1]:<5}{mutant[0]}",
                flush=True,
            )
        if more:
            print("# also: a further mutant, and where the check fails on it.", end="")
            print(" gap: a mutant that no check finds.")
        for (kind, check, mutant), run in more_runs.items():
            r = run.result()
            total["mutant"] += r.seconds
            if kind == "also" and "proof" in args.parts and not runs[check, "proof"].result().ok:
                r = Result(False, "no proof", r.seconds)
            text = "not-found" if r.ok and kind == "gap" else r.text if r.ok else f"BAD({r.text})"
            if not r.ok:
                bad += 1
                print(f"{kind} {check} {mutant}: {r.text}\n{r.log[-2500:]}", file=sys.stderr)
            print(
                f"{kind:<5}{check:<24}{depths[check]:<9}{text:<26} {r.seconds!s:<5}{mutant}",
                flush=True,
            )
    print(f"# {len(chosen)} checks, {len(runs) + len(more_runs)} runs, {bad} not as required.")
    seconds = ", ".join(f"{p} {total[p]}" for p in args.parts)
    elapsed = round(time.monotonic() - begin)
    print(f"# solver seconds: {seconds}. Elapsed {elapsed} s, {args.jobs} jobs.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

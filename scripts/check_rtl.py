"""Lint every RTL module and check that it can be synthesized.

Every .sv file in the given folders (default: rtl/) holds one module or one
package with the file's name. Each module is checked on its own, as the top
level with its default parameters:

  1. Verilator lint with -Wall; any warning fails.
  2. Yosys: read with the slang reader (decision D-039), elaborate, and
     synthesize to generic gates. A latch, a combinational loop (also through
     submodules), a signal with several drivers or none, or a flip-flop with an
     asynchronous reset or set fails.

A folder can have a file configurations.txt that lists more configurations to check, one
per line: a module, then NAME=VALUE for a parameter or +NAME for a macro that is
defined. Text after # is a comment. A line that starts with "small" gives the settings with which
Yosys checks a module instead of its defaults: it makes registers of a memory, which takes
forever for a large one. The lint uses the defaults.

The models of vendor blocks in tb/models are read with every module, so that a module that has one
can be checked. They are not checked themselves.

Packages are read first, in an order that satisfies their imports. At most
--jobs modules are checked at a time (default JOBS, or 2). Each may have Yosys and the
ABC process that it starts running for a moment at the same time. Exits 1 if any check fails.

Usage (after `source scripts/tool_env.sh`):
    python scripts/check_rtl.py [--jobs N] [FOLDER ...]
"""

import argparse
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = sorted((ROOT / "tb" / "models").glob("*.sv"))
TIMEOUT_S = 300

# Cells that must not appear after "proc": latches and asynchronous resets.
FORBIDDEN_CELLS = (
    "t:$dlatch t:$adlatch t:$dlatchsr t:$sr t:$adff t:$adffe t:$aldff t:$aldffe t:$dffsr t:$dffsre"
)


def strip_comments(text: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", " ", text, flags=re.DOTALL)


def classify(path: Path) -> str:
    """package or module; an error if the file does not hold exactly one."""
    text = strip_comments(path.read_text())
    units = re.findall(r"^\s*(package|module)\s+(?:automatic\s+)?(\w+)", text, re.MULTILINE)
    if len(units) != 1 or units[0][1] != path.stem:
        sys.exit(f"{path}: must hold one module or package named {path.stem}, found {units}")
    return units[0][0]


def order_packages(packages: list[Path]) -> list[Path]:
    """Packages in dependency order (a package after those it uses)."""
    names = {p.stem: p for p in packages}
    uses = {
        n: {u for u in re.findall(r"(\w+)::", strip_comments(p.read_text())) if u in names} - {n}
        for n, p in names.items()
    }
    ordered: list[Path] = []
    done: set[str] = set()
    while len(done) < len(names):
        ready = sorted(n for n in names if n not in done and uses[n] <= done)
        if not ready:
            sys.exit(f"packages import each other: {sorted(set(names) - done)}")
        for n in ready:
            ordered.append(names[n])
            done.add(n)
    return ordered


def read_configurations(
    folders: list[Path], modules: set[str]
) -> tuple[list[tuple[str, list[str]]], dict[str, list[str]]]:
    """(module, settings) of the lines of the folders' configurations.txt, and the small ones."""
    out: list[tuple[str, list[str]]] = []
    small: dict[str, list[str]] = {}
    for file in (d / "configurations.txt" for d in folders):
        for line in file.read_text().splitlines() if file.exists() else []:
            words = line.partition("#")[0].split()
            if not words:
                continue
            is_small = words[0] == "small"
            module, *settings = words[is_small:] or [""]
            if module not in modules or not settings:
                sys.exit(f"{file}: needs a module of the folder and its settings: {line}")
            if not all(re.fullmatch(r"\+\w+|\w+=[\w']+", s) for s in settings):
                sys.exit(f"{file}: a setting must be NAME=VALUE or +NAME: {line}")
            if is_small:
                small[module] = settings
            else:
                out.append((module, settings))
    return out, small


def run(cmd: list[str]) -> tuple[bool, str]:
    # Yosys would start an ABC process for every processor, for each of the jobs.
    env = os.environ | {"YOSYS_MAX_THREADS": "1"}
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=ROOT, env=env
        )
    except subprocess.TimeoutExpired:
        return False, f"no result after {TIMEOUT_S} s"
    return r.returncode == 0, r.stdout + r.stderr


def lint(top: str, settings: list[str], sources: list[Path]) -> tuple[bool, str]:
    cmd = ["verilator", "--lint-only", "-Wall", "--quiet", "--top-module", top]
    cmd += [f"+define{s}" if s[0] == "+" else f"-G{s}" for s in settings]
    return run([*cmd, *map(str, sources)])


def synthesize(top: str, settings: list[str], sources: list[Path]) -> tuple[bool, str]:
    options = " ".join(f"-D {s[1:]}" if s[0] == "+" else f"-G {s}" for s in settings)
    # read_slang takes file names as they are, without quotes.
    files = " ".join(map(str, sources))
    script = "; ".join(
        [
            f"read_slang --top {top} {options} {files}",
            f"hierarchy -check -top {top}",
            "proc",
            f"select -assert-none {FORBIDDEN_CELLS}",
            "flatten",
            "opt_clean",
            "check -assert",
            f"synth -top {top}",
            "check -assert",
        ]
    )
    return run(["yosys", "-q", "-m", "slang", "-p", script])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "2")))
    ap.add_argument("folders", nargs="*", type=Path, default=[ROOT / "rtl"])
    args = ap.parse_args()

    files = sorted(f.resolve() for d in args.folders for f in d.rglob("*.sv"))
    if ROOT.resolve() in {p for f in files for p in f.parents}:
        files = [f.relative_to(ROOT.resolve()) for f in files]
    if any(" " in str(f) for f in files):
        sys.exit("Yosys cannot read a file name with a space")
    kinds = {f: classify(f) for f in files}
    packages = order_packages([f for f in files if kinds[f] == "package"])
    modules = [f for f in files if kinds[f] == "module"]
    if not modules:
        print(f"no modules in {', '.join(map(str, args.folders))}: nothing to check")
        return 0
    sources = [*packages, *modules, *MODELS]

    checks: list[tuple[str, list[str]]] = [(m.stem, []) for m in modules]
    extra, small = read_configurations(args.folders, {m.stem for m in modules})
    checks += extra

    def check(item: tuple[str, list[str]]) -> tuple[bool, str]:
        module, settings = item
        name = " ".join([module, *settings])
        for step, function in (("lint", lint), ("Yosys", synthesize)):
            if function is synthesize and not settings:
                settings = small.get(module, [])
            ok, out = function(module, settings, sources)
            if not ok:
                return False, f"FAIL  {name} ({step})\n{out.rstrip()}"
        return True, f"PASS  {name}"

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        results = list(pool.map(check, checks))
    for _, text in results:
        print(text)
    failed = sum(not ok for ok, _ in results)
    print(f"{len(modules)} modules and {len(extra)} more configurations checked, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

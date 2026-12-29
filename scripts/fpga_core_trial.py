"""Compile the core alone in Quartus for the DE10-Lite and report its clock limit.

fpga/core_trial holds the top level, which puts a register on every port of the core, and
the scripts for Quartus. Five builds are made, one after the other:

    core-50MHz   the core alone, with the 50 MHz clock of the board
    core-limit   the same with a clock that it cannot reach. The fitter stops improving a
                 path that is fast enough, so only this build shows the highest clock
    ram-50MHz    at 50 MHz, but block RAM answers the core instead of registers
    ram-effort   the same with the setting of Quartus that does most for speed
    ram-40MHz    as ram-50MHz, at 40 MHz

These are results of the vendor's timing analysis. Nothing is run on a board.

Quartus runs on Windows with at most 2 threads, in a folder outside the repository. It takes
about 4 minutes for a build, and nothing else should run at the same time. Results are kept
there together with a hash of everything that went into them, and are used again while
nothing changes, so the report can be written again in a second.

--report refuses to run if a source has changes. --check does not need Quartus: it fails if
the committed report does not belong to the current sources.

Usage:
    python scripts/fpga_core_trial.py [BUILD ...]
    python scripts/fpga_core_trial.py --report > reports/fpga_core_trial.txt
    python scripts/fpga_core_trial.py --check
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "reports" / "fpga_core_trial.txt"
QUARTUS = Path(os.environ.get("QUARTUS_ROOT", "/mnt/c/intelFPGA_lite/22.1std/quartus")) / "bin64"
BUILD_ROOT = Path(os.environ.get("FPGA_BUILD_DIR", "/mnt/c/fpga_build"))
# The folders of the core, not all of rtl: other RTL does not change these results.
RTL = ("rtl/common", "rtl/inorder", "rtl/priv")
SOURCES = (*RTL, "fpga/core_trial", "scripts/fpga_core_trial.py")
SEED = 1  # of the fitter
TIMEOUT_S = 900  # for one program of Quartus; the fitter takes about 2 minutes

# Name: MEMORY parameter of the top level, clock period in ns, optimization mode of Quartus.
BUILDS = {
    "core-50MHz": (0, 20.0, "BALANCED"),
    "core-limit": (0, 15.0, "BALANCED"),
    "ram-50MHz": (1, 20.0, "BALANCED"),
    "ram-effort": (1, 20.0, "AGGRESSIVE PERFORMANCE"),
    "ram-40MHz": (1, 25.0, "BALANCED"),
}
BLOCKS = ("fetch_unit", "decoder", "regfile", "alu", "branch_compare", "muldiv", "csr_file")


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def header() -> list[str]:
    return [f"# {path}: {git('rev-parse', f'HEAD:{path}')}" for path in SOURCES]


@dataclass
class Path_:
    """The worst path of one corner: (total delay, delay added, name) of its points."""

    slack: float
    levels: int
    start: str
    end: str
    points: list[tuple[float, float, str, str]] = field(default_factory=list)


@dataclass
class Result:
    period: float
    corners: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    fmax: dict[str, float] = field(default_factory=dict)
    starts: dict[str, dict[str, str]] = field(default_factory=dict)
    ends: dict[str, dict[str, str]] = field(default_factory=dict)
    paths: dict[str, Path_] = field(default_factory=dict)
    resources: dict[str, str] = field(default_factory=dict)
    blocks: dict[str, list[str]] = field(default_factory=dict)
    warnings: Counter[str] = field(default_factory=Counter)
    unconstrained: int = 0
    version: str = ""


def sources() -> list[Path]:
    files = [f for d in RTL for f in sorted((ROOT / d).glob("*.sv"))]
    return files + sorted((ROOT / "fpga/core_trial").iterdir())


def key(settings: tuple[int, float, str]) -> str:
    digest = hashlib.sha256(f"{settings} {SEED}".encode())
    for f in sources():
        digest.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return digest.hexdigest()


def stop_quartus(since: datetime) -> None:
    """Stop the programs of this script that are still running on Windows.

    Ending a Windows program from here does not end the programs that it started. Only those of
    this project that started after the given time are stopped.
    """
    command = (
        "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'quartus*' -and "
        "$_.CommandLine -match 'core_trial|compile.tcl|timing.tcl' -and "
        f"$_.CreationDate -ge [datetime]'{since:%Y-%m-%d %H:%M:%S}' }} | "
        "ForEach-Object { Stop-Process -Force -Id $_.ProcessId }"
    )
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], check=True)


def quartus(folder: Path, log: str, program: str, *args: str) -> None:
    start = datetime.now()
    with (folder / log).open("w") as out:
        try:
            status = subprocess.run(
                [QUARTUS / program, *args], cwd=folder, stdout=out, stderr=out, timeout=TIMEOUT_S
            ).returncode
        except BaseException as reason:
            stop_quartus(start)
            if not isinstance(reason, subprocess.TimeoutExpired):
                raise
            sys.exit(f"{program} did not finish in {TIMEOUT_S} s, see {folder / log}")
    if status != 0:
        errors = [x for x in (folder / log).read_text().splitlines() if "Error" in x]
        sys.exit(f"{program} failed, see {folder / log}\n" + "\n".join(errors[:10]))


def build(name: str) -> Path:
    """Folder with the results of a build, made unless it is there for the same sources."""
    memory, period, mode = BUILDS[name]
    folder = BUILD_ROOT / "core_trial" / name
    stamp = folder / "sources.sha256"
    if stamp.exists() and stamp.read_text() == key(BUILDS[name]):
        print(f"{name}: results are current", file=sys.stderr)
        return folder
    if not (QUARTUS / "quartus_sh.exe").exists():
        sys.exit(f"Quartus is not in {QUARTUS}")
    print(f"{name}: compiling", file=sys.stderr)
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    for f in sources():
        shutil.copyfile(f, folder / f.name)
    quartus(
        folder, "compile.log", "quartus_sh.exe", "-t", "compile.tcl",
        str(memory), f"{period:.3f}", str(SEED), mode,
    )  # fmt: skip
    quartus(folder, "timing.log", "quartus_sta.exe", "-t", "timing.tcl")
    stamp.write_text(key(BUILDS[name]))
    return folder


def table_rows(text: str, title: str) -> list[list[str]]:
    """Cells of the rows of a table in a report of Quartus."""
    lines = text.splitlines()
    first = next(i for i, x in enumerate(lines) if x.startswith(f"; {title}"))
    rows = []
    for line in lines[first + 2 :]:
        if line.startswith(";"):
            rows.append([c.strip() for c in line.strip(";").split(";")])
        elif not line.startswith("+"):
            break
    return rows


def read(name: str) -> Result:
    folder = build(name)
    result = Result(BUILDS[name][1])
    path = None
    for line in (folder / "timing.txt").read_text().splitlines():
        kind, *f = line.split("|")
        if kind == "CORNER":
            result.corners[f[0]] = (float(f[1]), float(f[2]), float(f[3]))
        elif kind == "FMAX":
            result.fmax[f[0]] = float(f[1])
        elif kind == "FROM":
            result.starts.setdefault(f[0], {})[f[1]] = f[2]
        elif kind == "TO":
            result.ends.setdefault(f[0], {})[f[1]] = f[2]
        elif kind == "PATH":
            # Names hold the same separator, so they are cut at the top of the hierarchy.
            start, end = split_names("|".join(f[3:]))
            path = Path_(float(f[1]), int(f[2]), start, end)
            result.paths[f[0]] = path
        elif kind == "POINT" and path:
            path.points.append((float(f[0]), float(f[1]), f[2], short("|".join(f[3:]))))
    fit = (folder / "core_trial.fit.rpt").read_text(errors="replace")
    summary = (folder / "core_trial.fit.summary").read_text()
    for item in (
        "Total logic elements",
        "Total combinational functions",
        "Dedicated logic registers",
        "Total memory bits",
        "Embedded Multiplier 9-bit elements",
    ):
        found = re.search(rf"^\s*{re.escape(item)} : (.*?)\s*$", summary, re.MULTILINE)
        result.resources[item] = found[1] if found else "MISSING"
    rows = table_rows(fit, "Fitter Resource Utilization by Entity")
    columns = [rows[0].index(c) for c in ("Logic Cells", "Dedicated Logic Registers", "M9Ks")]
    columns.append(rows[0].index("DSP Elements"))
    for row in rows[1:]:
        result.blocks.setdefault(row[0].strip("|").split(":")[0], [row[c] for c in columns])
    result.resources["Memory blocks (M9K, 182 in the device)"] = rows[1][columns[2]]
    result.version = re.search(r"Version : (.*)", summary)[1]
    log = (folder / "compile.log").read_text(errors="replace")
    log += (folder / "timing.log").read_text(errors="replace")
    for line in re.findall(r"^\s*((?:Critical )?Warning \(\d+\): .*)", log, re.MULTILINE):
        result.warnings[re.sub(r" File: .*", "", line).strip()] += 1
    for row in table_rows(
        (folder / "unconstrained.rpt").read_text(), "Unconstrained Paths Summary"
    ):
        result.unconstrained += sum(int(c) for c in row[1:] if c.isdigit())
    return result


def split_names(text: str) -> tuple[str, str]:
    """Start and end of a path from "start|end", where both hold the separator too."""
    tops = r"(?=inorder_core:u_core\||dmem_|imem_|altsyncram:|o_|rst_q)"
    parts = [p.strip("|") for p in re.split(rf"\|{tops}", text)]
    if len(parts) != 2:
        sys.exit(f"cannot tell the start of a path from its end: {text}")
    return short(parts[0]), short(parts[1])


def short(name: str) -> str:
    """A name without the module names and the top of the hierarchy."""
    name = re.sub(r"\w+:(\w+)\|", r"\1|", name)
    return name.removeprefix("u_core|").replace("|", ".")


def describe(path: Path_) -> list[str]:
    """The path, one line for each cell; a carry chain is one line."""
    lines = [f"    {'ns':>7}  {'+ns':>6}  point"]
    wire = chain = 0.0
    links = 0
    clock = next((p[0] for p in path.points if p[2] == "clknet"), 0.0)

    def end_chain(total: float) -> None:
        nonlocal chain, links
        if links:
            lines.append(f"    {total - clock:7.3f}  {chain:6.3f}  carry chain, {links} cells")
        chain, links = 0.0, 0

    before = clock
    for total, added, kind, name in path.points:
        if kind in ("launch", "clknet"):
            continue
        if kind == "ic":
            wire = added
            continue
        added += wire
        if name.endswith("cout"):
            chain += added
            links += 1
        elif added:
            end_chain(before)
            lines.append(f"    {total - clock:7.3f}  {added:6.3f}  {name}")
        wire = 0.0
        before = total
    end_chain(before)
    return lines


def report(names: list[str]) -> None:
    results = {name: read(name) for name in names}
    print(f"# Quartus: {next(iter(results.values())).version}")
    print("# device: 10M50DAF484C7G, fitter seed 1")
    print("#")
    print("# The core alone, compiled for the FPGA of the DE10-Lite. These numbers come from")
    print("# the timing analysis of the tool. The core has not run on a board.")
    print("# core-50MHz: a register on every port. core-limit: the same with a clock that is")
    print(
        "# too fast on purpose. ram-*: 128 KiB of block RAM answers instead. ram-effort: with the"
    )
    print('# optimization mode "Aggressive Performance"; all others have the default, "Balanced".')

    print("\nTiming (slack in ns, negative means too slow; the slower corner decides)\n")
    print(f"{'build':<12}{'clock':>7}  {'corner':<22}{'setup':>8}{'hold':>8}{'pulse':>8}{'MHz':>9}")
    for name, r in results.items():
        for corner, slacks in r.corners.items():
            text = "".join(f"{s:8.3f}" for s in slacks)
            print(f"{name:<12}{1000 / r.period:7.2f}  {corner:<22}{text}{r.fmax[corner]:9.2f}")
    print("\nMHz: the highest clock of that placement in that corner.")
    print("\nHighest clock over all corners")
    for name, r in results.items():
        print(f"  {name:<12}{min(r.fmax.values()):7.2f} MHz")
    print("\nPaths without a constraint")
    for name, r in results.items():
        print(f"  {name:<12}{r.unconstrained:4d}")

    print("\nWorst setup slack by the place where a path starts, slowest corner")
    for name, r in results.items():
        worst = min(r.corners, key=lambda c: r.corners[c][0])
        for start, slack in r.starts[worst].items():
            if slack != "none":
                print(f"  {name:<12}{start:<22}{float(slack):7.3f}")

    print("\nWorst setup slack by the place where a path ends, slowest corner")
    for name, r in results.items():
        worst = min(r.corners, key=lambda c: r.corners[c][0])
        for end, slack in r.ends[worst].items():
            print(f"  {name:<12}{end:<22}{float(slack):7.3f}")

    print("\nCritical path of each build, slowest corner")
    print("(time since the clock edge at the first register; each delay with the wire before it)")
    for name, r in results.items():
        worst = min(r.corners, key=lambda c: r.corners[c][0])
        for text, path in (
            ("", r.paths[worst]),
            (", worst path that does not end in a counter", r.paths[f"{worst}, other"]),
        ):
            if text and path.end == r.paths[worst].end:
                continue
            print(f"\n  {name}{text}: slack {path.slack:.3f} ns, {path.levels} levels of logic")
            print(f"    from {path.start}\n    to   {path.end}")
            print("\n".join(describe(path)))

    print("\nResources")
    for item in next(iter(results.values())).resources:
        print(f"  {item}")
        for name, r in results.items():
            print(f"    {name:<12}{r.resources[item]}")
    first = results[names[0]]
    print(f"\nBlocks of {names[0]} (logic elements, registers, multipliers of 9 bits)")
    print("In parentheses: without the blocks inside.")
    for block in ("inorder_core", *BLOCKS):
        cells, registers, _, multipliers = first.blocks[block]
        print(f"  {block:<16}{cells:>14}{registers:>14}{multipliers:>4}")

    print("\nWarnings of the tool")
    for name, r in results.items():
        for text, count in sorted(r.warnings.items()):
            print(f"  {name:<12}{count:3d}  {text}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true", help="print the report, with its sources")
    ap.add_argument("--check", action="store_true", help="does the report belong to the sources?")
    ap.add_argument("builds", nargs="*", metavar="BUILD", help=", ".join(BUILDS))
    args = ap.parse_args()
    if unknown := set(args.builds) - set(BUILDS):
        ap.error(f"no such build: {', '.join(sorted(unknown))}")

    if args.check:
        named = [x for x in REPORT.read_text().splitlines() if re.match(r"# (rtl|fpga|scr)", x)]
        if named != header():
            print("BAD   the report belongs to other sources:")
            print("\n".join(f"  report {a}" for a in named))
            print("\n".join(f"  now    {a}" for a in header()))
            return 1
        print("the report belongs to the current sources")
        return 0
    if args.report:
        if args.builds:
            ap.error("--report is always about every build")
        if changes := git("status", "--porcelain", "--", *SOURCES):
            sys.exit(f"commit these first, the report names their trees:\n{changes}")
        print("# made by: python scripts/fpga_core_trial.py --report")
        print("\n".join(header()))
    report(args.builds or list(BUILDS))
    return 0


if __name__ == "__main__":
    sys.exit(main())

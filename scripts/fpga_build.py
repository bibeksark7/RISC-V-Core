"""Build the system on chip for the DE10-Lite in Quartus and report timing and resources.

The build has rtl/soc/de10lite_top.sv as its top level and one program in the RAM, the CoreMark run
for a result. fpga/de10lite has the pins, the constraints and the scripts for Quartus. The file for
the board is de10lite_top.sof in the build folder. This script does not program a board, and its
numbers are those of the vendor's timing analysis.

The report is good only if all of this holds, otherwise the script exits 1:

- no negative slack in any corner: setup, hold, recovery, removal and pulse width;
- the clock of the system has a period of 25 ns, and no path is without a constraint;
  the tool ignores no constraint;
- the RAM is block RAM in the mode that spec section 2.3 needs: a read on one port gets
  the old data while the other port writes the word;
- its contents in the build are those of the program file;
- each pin is where fpga/de10lite/pins.tcl puts it;
- every warning of the tool is one that is explained here.

Quartus runs on Windows with at most 2 threads, in a folder outside the repository. It takes about
20 minutes, most of them for reading the contents of the RAM, and nothing else should run at the
same time. The results are kept there with a hash of everything that went into them, and are used
again while nothing changes.

--report refuses to run if a source has changes. --check does not need Quartus: it fails if the
committed report does not belong to the current sources or does not end with a pass.

Usage (after `source scripts/tool_env.sh`):
    python scripts/fpga_build.py
    python scripts/fpga_build.py --report > reports/fpga_de10lite.txt
    python scripts/fpga_build.py --check
"""

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from quartus import (
    BUILD_ROOT,
    ROOT,
    check_report,
    git,
    header,
    quartus,
    table_rows,
    unconstrained_paths,
    warnings,
)

REPORT = ROOT / "reports" / "fpga_de10lite.txt"
FPGA = ROOT / "fpga" / "de10lite"
PROGRAM = "coremark-performance"
PROGRAM_HEX = ROOT / "build" / "soc" / "benchmarks" / f"{PROGRAM}.hex"
FOLDER = BUILD_ROOT / "de10lite"
TOP = "de10lite_top"
SOURCES = (
    "rtl",
    "fpga/de10lite",
    "scripts/fpga_build.py",
    "scripts/quartus.py",
    "sw/benchmarks",
    "sw/soc",
    "third_party/coremark",
)
SEED = 1  # of the fitter
PERIOD_NS = 25.0
PASS = "# Every condition holds."
SLACKS = ("setup", "hold", "recovery", "removal", "pulse")

# Every warning of the tool must match one of these.
EXPLAINED = {
    r"\(10762\): .* decoder\.sv": "The case compares the whole instruction. It has a default.",
    r"\(13024\): Output pins are stuck": "Those of the next warnings.",
    r"\(13410\): Pin \"HEX[0-5]\[7\]\" is stuck at VCC": "Decimal point, always off (spec 2.5).",
    r"\(13410\): Pin \"LEDR\[[89]\]\" is stuck at GND": "LED without a use, always off (spec 2.5).",
    r"\(169177\): 2 pins must meet": "The clock and the button. They are inputs of 3.3 V, with the "
    "I/O standards of the board's documentation.",
    r"\(292013\): Feature LogicLock": "A feature of the paid edition, not used here.",
}


@dataclass
class Result:
    clocks: dict[str, float] = field(default_factory=dict)
    corners: dict[str, dict[str, float | None]] = field(default_factory=dict)
    fmax: dict[str, float] = field(default_factory=dict)
    path: dict[str, tuple[int, str]] = field(default_factory=dict)
    ends: dict[str, str] = field(default_factory=dict)
    resources: dict[str, str] = field(default_factory=dict)
    blocks: dict[str, list[str]] = field(default_factory=dict)
    ram: dict[str, str] = field(default_factory=dict)
    ram_contents_equal: bool = False
    pins: dict[str, tuple[str, str]] = field(default_factory=dict)
    warnings: Counter[str] = field(default_factory=Counter)
    unconstrained: int = 0
    ignored_constraints: bool = False
    version: str = ""


def rtl_files() -> list[Path]:
    return [
        f for d in ("common", "inorder", "priv", "soc") for f in (ROOT / "rtl" / d).glob("*.sv")
    ]


def files() -> list[Path]:
    return [*sorted(rtl_files()), *sorted(FPGA.iterdir()), PROGRAM_HEX]


def key() -> str:
    digest = hashlib.sha256(str(SEED).encode())
    for f in files():
        digest.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return digest.hexdigest()


def build() -> None:
    """Leaves the results in FOLDER, made unless they are there for the same files."""
    make = ["make", "-s", "-C", str(ROOT / "sw/benchmarks"), "PLATFORM=soc", f"PROGRAMS={PROGRAM}"]
    subprocess.run(make, check=True, stdout=sys.stderr)
    stamp = FOLDER / "sources.sha256"
    if stamp.exists() and stamp.read_text() == key():
        print("the results are current", file=sys.stderr)
        return
    print("compiling", file=sys.stderr)
    if FOLDER.exists():
        shutil.rmtree(FOLDER)
    FOLDER.mkdir(parents=True)
    for f in files():
        shutil.copyfile(f, FOLDER / ("program.hex" if f == PROGRAM_HEX else f.name))
    quartus(FOLDER, TOP, "compile.log", "quartus_sh.exe", "-t", "compile.tcl", str(SEED))
    quartus(FOLDER, TOP, "timing.log", "quartus_sta.exe", "-t", "timing.tcl")
    stamp.write_text(key())


# ------------------------------------------------------------------------- results


def mif_words(text: str) -> dict[int, int]:
    """Words of a memory initialization file, which has hexadecimal or binary numbers."""
    bases = {"HEX": 16, "BIN": 2, "UNS": 10}
    address = bases[re.search(r"ADDRESS_RADIX\s*=\s*(\w+)", text)[1]]
    data = bases[re.search(r"DATA_RADIX\s*=\s*(\w+)", text)[1]]
    words = {}
    for first, last, value in re.findall(
        r"^\s*\[?(\w+)(?:\.\.(\w+)\])?\s*:\s*(\w+)\s*;", text, re.MULTILINE
    ):
        start = int(first, address)
        for i in range(start, int(last, address) + 1 if last else start + 1):
            words[i] = int(value, data)
    return words


def ram_contents_equal(name: str) -> bool:
    """Is what Quartus read from program.hex, in its own file, the program?"""
    found = list(FOLDER.rglob(Path(name).name))
    program = [int(word, 16) for word in PROGRAM_HEX.read_text().split()]
    return bool(found) and mif_words(found[0].read_text()) == dict(enumerate(program))


def number(text: str) -> float | None:
    return None if text == "none" else float(text)


def read_timing(result: Result) -> None:
    for line in (FOLDER / "timing.txt").read_text().splitlines():
        kind, *f = line.split("|", 3 if line.startswith("FROM") else 2)
        if kind == "CLOCK":
            result.clocks["|".join(f[1:])] = float(f[0])
        elif kind == "CORNER":
            values = map(number, line.split("|")[2:])
            result.corners[f[0]] = dict(zip(SLACKS, values, strict=True))
        elif kind == "FMAX":
            result.fmax[f[0]] = min(float(f[1].split("|")[0]), result.fmax.get(f[0], 1e9))
        elif kind == "FROM":
            result.path[f[0]] = (int(f[1]), f[2])
        elif kind == "TO":
            result.ends[f[0]] = "|".join(f[1:])


def read_resources(result: Result) -> None:
    fit = (FOLDER / f"{TOP}.fit.rpt").read_text(errors="replace")
    summary = (FOLDER / f"{TOP}.fit.summary").read_text()
    result.version = re.search(r"Version : (.*)", summary)[1]
    for item in (
        "Total logic elements",
        "Total combinational functions",
        "Dedicated logic registers",
        "Total memory bits",
        "Embedded Multiplier 9-bit elements",
        "Total PLLs",
        "Total pins",
    ):
        found = re.search(rf"^\s*{re.escape(item)} : (.*?)\s*$", summary, re.MULTILINE)
        result.resources[item] = found[1] if found else "MISSING"
    rows = table_rows(fit, "Fitter Resource Utilization by Entity")
    names = ("Logic Cells", "Dedicated Logic Registers", "M9Ks", "DSP Elements")
    columns = [rows[0].index(c) for c in names]
    for row in rows[1:]:
        result.blocks.setdefault(row[0].strip("|").split(":")[0], [row[c] for c in columns])
    result.resources["Memory blocks (M9K, 182 in the device)"] = rows[1][columns[2]]

    rows = table_rows(fit, "Fitter RAM Summary")
    if len(rows) == 2:
        result.ram = dict(zip(rows[0], rows[1], strict=True))
        result.ram_contents_equal = ram_contents_equal(result.ram["MIF"])
    synthesis = (FOLDER / f"{TOP}.map.rpt").read_text(errors="replace")
    modes = re.findall(r"^; READ_DURING_WRITE_MODE_MIXED_PORTS\s*; (\w+)", synthesis, re.MULTILINE)
    result.ram["mixed ports"] = " ".join(sorted(set(modes))) or "MISSING"

    for table in ("Input Pins", "Output Pins"):
        head, *rows = table_rows(fit, table)
        location, standard = head.index("Pin #"), head.index("I/O Standard")
        for row in rows:
            result.pins[row[0]] = (row[location], row[standard])


def read() -> Result:
    result = Result(warnings=warnings(FOLDER), unconstrained=unconstrained_paths(FOLDER))
    ignored = (FOLDER / "ignored.rpt").read_text()
    result.ignored_constraints = "No constraints were ignored." not in ignored
    read_timing(result)
    read_resources(result)
    return result


def wanted_pins() -> dict[str, str]:
    return dict(re.findall(r"^    (\w\S*) +([A-Z]+\d+)$", (FPGA / "pins.tcl").read_text(), re.M))


def explanation(warning: str) -> str | None:
    return next((why for regex, why in EXPLAINED.items() if re.search(regex, warning)), None)


def problems(r: Result) -> list[str]:
    bad = [
        f"{corner}: {kind} slack is {slack}"
        for corner, slacks in r.corners.items()
        for kind, slack in slacks.items()
        if (slack is None and kind in ("setup", "hold", "pulse")) or (slack or 0) < 0
    ]
    if len(r.corners) != 3:
        bad.append(f"{len(r.corners)} corners instead of 3")
    if sorted(r.clocks.values()) != [20.0, PERIOD_NS]:
        bad.append(f"the clocks are {r.clocks}")
    if r.unconstrained:
        bad.append(f"{r.unconstrained} paths without a constraint")
    if r.ignored_constraints:
        bad.append("the tool ignores a constraint")
    if r.ram["mixed ports"] != "OLD_DATA":
        bad.append(f"a read on the other port during a write gives {r.ram['mixed ports']}")
    if r.ram.get("Mode") != "True Dual Port":
        bad.append(f"the RAM is {r.ram.get('Mode', 'not block RAM')}")
    if not r.ram_contents_equal:
        bad.append("the contents of the RAM are not those of the program")
    if {name: pin for name, (pin, _) in r.pins.items()} != wanted_pins():
        bad.append("a pin is not where pins.tcl puts it")
    bad += [f"not explained: {w}" for w in sorted(r.warnings) if explanation(w) is None]
    return bad


# -------------------------------------------------------------------------- report


def short(name: str) -> str:
    """A name in the hierarchy without the names of the modules."""
    return re.sub(r"\w+:(\w+)\|", r"\1|", name).replace("|", ".")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def slack_text(slack: float | None) -> str:
    return f"{'none':>10}" if slack is None else f"{slack:10.3f}"


def report(r: Result) -> None:
    print(f"# Quartus: {r.version}")
    print(f"# device: 10M50DAF484C7G, fitter seed {SEED}, program in the RAM: {PROGRAM}")
    print("#")
    print("# The system on chip for the DE10-Lite at 40 MHz. These numbers come from the timing")
    print("# analysis of the tool. Nothing here was measured on a board.")

    print("\nClocks")
    for name, period in r.clocks.items():
        print(f"  {period:7.3f} ns  {1000 / period:6.2f} MHz  {short(name)}")
    print("\nTiming (worst slack in ns; the slowest corner decides)\n")
    print(f"  {'corner':<24}{''.join(f'{kind:>10}' for kind in SLACKS)}{'MHz':>10}")
    for corner, slacks in r.corners.items():
        text = "".join(slack_text(slack) for slack in slacks.values())
        print(f"  {corner:<24}{text}{r.fmax[corner]:10.2f}")
    print("\n  recovery and removal: none, because no register has an asynchronous reset.")
    print("  MHz: the highest clock of this placement in that corner.")
    print(
        f"  Paths without a constraint: {r.unconstrained}. Constraints that the tool ignores: none."
    )
    worst = min(r.corners, key=lambda c: r.corners[c]["setup"] or 0)
    levels, start = r.path[worst]
    print(f"\nCritical path, slowest corner ({levels} levels of logic)")
    print(f"  from {short(start)}\n  to   {short(r.ends[worst])}")

    print("\nResources")
    for item, value in r.resources.items():
        print(f"  {item:<42}{value}")
    print("\n  Blocks (logic elements, registers, M9K, multipliers of 9 bits)")
    print("  In parentheses: without the blocks inside.")
    for block in (TOP, "soc_top", "inorder_core", "soc_ram", "uart", "board_output"):
        cells, registers, memory, multipliers = r.blocks[block]
        print(f"    {block:<16}{cells:>14}{registers:>14}{memory:>6}{multipliers:>4}")

    print("\nRAM")
    size = f"{r.ram['Port A Depth']} words of {r.ram['Port A Width']} bits"
    print(f"  {r.ram['Mode']}, {size}, {r.ram['M9Ks']} M9K")
    print(
        f"  Read on one port during a write of the same word on the other: {r.ram['mixed ports']}"
    )
    print("  Contents after configuration: equal to the program file, word by word")

    print("\nPins (locations of fpga/de10lite/pins.tcl)")
    standards = Counter(standard for _, standard in r.pins.values())
    print(f"  {len(r.pins)} pins, all at their location")
    for standard, count in sorted(standards.items()):
        print(f"  {count:3d}  {standard}")

    print("\nWarnings of the tool")
    for text, count in sorted(r.warnings.items()):
        print(f"  {count} x {text}\n      {explanation(text) or 'NOT EXPLAINED'}")

    print("\nFiles")
    print(f"  SHA-256 {sha256(PROGRAM_HEX)}  {PROGRAM}.hex")
    print(f"  SHA-256 {sha256(FOLDER / f'{TOP}.sof')}  {TOP}.sof")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true", help="print the report, with its sources")
    ap.add_argument("--check", action="store_true", help="does the report belong to the sources?")
    args = ap.parse_args()
    if args.check:
        if REPORT.read_text().splitlines()[-1:] != [PASS]:
            print("BAD   the report does not end with a pass")
            return 1
        return check_report(REPORT, SOURCES)
    if args.report:
        if changes := git("status", "--porcelain", "--", *SOURCES):
            sys.exit(f"commit these first, the report names their trees:\n{changes}")
        print("# made by: python scripts/fpga_build.py --report")
        print("\n".join(header(SOURCES)))
    build()
    result = read()
    report(result)
    if bad := problems(result):
        print("\n" + "\n".join(f"BAD: {line}" for line in bad))
        return 1
    print(f"\n{PASS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

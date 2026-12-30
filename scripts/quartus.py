"""Run programs of Quartus Prime Lite from WSL and read its reports.

Used by scripts/fpga_core_trial.py and scripts/fpga_build.py. Quartus runs on Windows, in a folder
outside the repository. Nothing else should run at the same time.
"""

import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUARTUS = Path(os.environ.get("QUARTUS_ROOT", "/mnt/c/intelFPGA_lite/22.1std/quartus")) / "bin64"
BUILD_ROOT = Path(os.environ.get("FPGA_BUILD_DIR", "/mnt/c/fpga_build"))
TIMEOUT_S = 1800  # for one program of Quartus


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def header(sources: tuple[str, ...]) -> list[str]:
    """The lines of a report that name the sources it was made from."""
    return [f"# {path}: {git('rev-parse', f'HEAD:{path}')}" for path in sources]


def check_report(report: Path, sources: tuple[str, ...]) -> int:
    """Exit status of --check: 1 if the report was made from other sources."""
    lines = report.read_text().splitlines()
    named = [x for x in lines if re.fullmatch(r"# \S+/\S+: [0-9a-f]{40}|# rtl: [0-9a-f]{40}", x)]
    if named != header(sources):
        print("BAD   the report belongs to other sources:")
        print("\n".join(f"  report {a}" for a in named))
        print("\n".join(f"  now    {a}" for a in header(sources)))
        return 1
    print("the report belongs to the current sources")
    return 0


def stop_quartus(since: datetime, project: str) -> None:
    """Stop the programs of a build that are still running on Windows.

    Ending a Windows program from here does not end the programs that it started. Only those of
    this project that started after the given time are stopped.
    """
    command = (
        "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'quartus*' -and "
        f"$_.CommandLine -match '{project}|compile.tcl|timing.tcl' -and "
        f"$_.CreationDate -ge [datetime]'{since:%Y-%m-%d %H:%M:%S}' }} | "
        "ForEach-Object { Stop-Process -Force -Id $_.ProcessId }"
    )
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], check=True)


def quartus(folder: Path, project: str, log: str, program: str, *args: str) -> None:
    """Run one program in the folder of a build, with its output in the file log."""
    if not (QUARTUS / program).exists():
        sys.exit(f"Quartus is not in {QUARTUS}")
    start = datetime.now()
    with (folder / log).open("w") as out:
        try:
            status = subprocess.run(
                [QUARTUS / program, *args], cwd=folder, stdout=out, stderr=out, timeout=TIMEOUT_S
            ).returncode
        except BaseException as reason:
            stop_quartus(start, project)
            if not isinstance(reason, subprocess.TimeoutExpired):
                raise
            sys.exit(f"{program} did not finish in {TIMEOUT_S} s, see {folder / log}")
    if status != 0:
        errors = [x for x in (folder / log).read_text().splitlines() if "Error" in x]
        sys.exit(f"{program} failed, see {folder / log}\n" + "\n".join(errors[:10]))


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


def warnings(folder: Path) -> Counter[str]:
    """Every warning in compile.log and timing.log, with how often it comes."""
    log = "".join(
        (folder / name).read_text(errors="replace") for name in ("compile.log", "timing.log")
    )
    found = re.findall(r"^\s*((?:Critical )?Warning(?: \(\d+\))?: .*)", log, re.MULTILINE)
    return Counter(re.sub(r" File: .*", "", line).strip() for line in found)


def unconstrained_paths(folder: Path) -> int:
    rows = table_rows((folder / "unconstrained.rpt").read_text(), "Unconstrained Paths Summary")
    return sum(int(c) for row in rows for c in row[1:] if c.isdigit())

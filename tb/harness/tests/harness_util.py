"""Helpers shared by the harness tests."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HARNESS_DIR = ROOT / "tb" / "harness"
BUILD = ROOT / "build" / "harness"
STUB_PROG = HARNESS_DIR / "stub" / "stub_prog.S"
MAKE_SEQ = HARNESS_DIR / "stub" / "make_seq.py"
COSIM_PROG = HARNESS_DIR / "stub" / "cosim_prog.S"
MCYCLEH_PROG = HARNESS_DIR / "stub" / "mcycleh_prog.S"
RISCV_TESTS = ROOT / "third_party" / "riscv-tests"
DIRECTED = sorted(f.stem for f in (ROOT / "sw" / "directed").glob("*.S"))
CROSS = "riscv64-unknown-elf-"
ARCH = ["-march=rv32im_zicsr_zifencei", "-mabi=ilp32"]
LINK = [
    "-nostdlib",
    "-nostartfiles",
    "-static",
    "-Wl,--no-warn-rwx-segments",
]
STATUS = {"pass": 0, "fail": 1, "timeout": 2, "error": 3, "mismatch": 4, "assertion": 5}

# Memory delay profiles: (imem ready, dmem ready, latency range).
PROFILES = {
    "default": [],
    "no-delay": [
        "--imem-ready",
        "1",
        "--dmem-ready",
        "1",
        "--imem-lat",
        "1:1",
        "--dmem-lat",
        "1:1",
    ],
    "slow": [
        "--imem-ready",
        "0.2",
        "--dmem-ready",
        "0.3",
        "--imem-lat",
        "3:12",
        "--dmem-lat",
        "2:9",
    ],
}


def random_state(seed: int) -> list[str]:
    """Options that start every register of the core with a random value instead of
    0, so that a register whose reset is missing shows."""
    return ["+verilator+rand+reset+2", f"+verilator+seed+{seed}"]


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=120, **kw)


def vtb(nret: int) -> Path:
    return BUILD / f"stub-nret{nret}" / "Vtb"


def build_elf(src: Path, elf: Path, *defines: str) -> None:
    r = run(
        [CROSS + "gcc", *ARCH, *LINK, "-T", ROOT / "sw/common/link.ld", *defines, "-o", elf, src]
    )
    assert r.returncode == 0, r.stderr

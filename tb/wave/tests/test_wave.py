"""The waveform program must not report success for a program that shows nothing."""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
BUILD = Path(os.environ.get("BUILD", ROOT / "build" / "wave"))
GCC = "riscv64-unknown-elf-gcc -march=rv32im_zicsr_zifencei -mabi=ilp32 -static -nostdlib".split()

PROGRAM = """
    .section .text.init, "ax"
    .globl _start
_start:
{body}
    li      a7, {code}
    la      a6, tohost
    sw      a7, 0(a6)
1:  j       1b
    .section .tohost, "aw"
    .balign 64
    .globl tohost, fromhost
tohost:     .dword 0
fromhost:   .dword 0
"""
FORWARD = "    li a0, 5\n" + 4 * "    nop\n" + 3 * "    addi a0, a0, 1\n"
LOAD_USE = "    la a1, fromhost\n    lw a2, 0(a1)\n    addi a2, a2, 1\n"


def run(tmp_path: Path, body: str, code: int = 1) -> subprocess.CompletedProcess:
    source, elf = tmp_path / "p.S", tmp_path / "p.elf"
    source.write_text(PROGRAM.format(body=body, code=code))
    link = ["-nostartfiles", "-Wl,--no-warn-rwx-segments", f"-T{ROOT}/sw/common/link.ld"]
    subprocess.run([*GCC, *link, "-o", elf, source], check=True)
    cmd = [BUILD / "sim" / "Vtb", elf, tmp_path / "p.fst"]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=100, check=False)


def test_both_events_found(tmp_path):
    r = run(tmp_path, FORWARD + LOAD_USE)
    assert r.returncode == 0, r.stderr
    assert "forwarding from MEM to EX: show" in r.stdout and "load-use stall: show" in r.stdout
    values = re.search(r"file (\w+) \(oldest\), WB (\w+), MEM (\w+)", r.stdout)
    assert [int(v, 16) for v in values.groups()] == [5, 6, 7]


@pytest.mark.parametrize(
    ("body", "code", "status", "message"),
    [
        (FORWARD, 1, 3, "no load-use stall"),
        (LOAD_USE, 1, 3, "no forwarding event"),
        (FORWARD + LOAD_USE, 7, 1, "failed with exit code 3"),
        ("1:  j 1b\n", 1, 2, "did not end"),
        ("    li a0, 0x40000000\n    lw a0, 0(a0)\n2:  j 2b\n", 1, 2, "did not end"),
    ],
    ids=["no-load", "no-forwarding", "failing-program", "endless", "trap-without-handler"],
)
def test_nothing_to_show(tmp_path, body, code, status, message):
    r = run(tmp_path, body, code)
    assert r.returncode == status, r.stdout + r.stderr
    assert message in r.stderr


def test_missing_program(tmp_path):
    r = subprocess.run(
        [BUILD / "sim" / "Vtb", tmp_path / "none.elf", tmp_path / "p.fst"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 4 and "wave:" in r.stderr

"""Measure the CSR map of the pinned Spike in the core's configuration.

Builds two bare-metal programs and runs them on Spike with a commit log:
  1. Read every CSR address 0x000-0xFFF; a trap handler skips the ones that trap.
  2. For every CSR that exists: read it before any trap has happened (first-read
     value), then write all-ones and read back, write zero and read back, and
     restore it.

The report lists, for each existing CSR, the first-read value, the value after
each write, and whether the write trapped. spec.md section 4 is based on it.
The output has no dates and no absolute paths, so it can be regenerated and
compared.

Usage (spike and riscv64-unknown-elf-gcc on PATH, for example after
`source scripts/tool_env.sh`):
    python scripts/spike_csr_probe.py > reports/spike_csr_map.txt
"""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK_LD = ROOT / "sw" / "common" / "link.ld"
ISA = "rv32im_zicsr_zifencei"
SPIKE_FLAGS = [f"--isa={ISA}", "--priv=m", "--pmpregions=0", "--triggers=0", "--wfi-as-nop"]
CC = "riscv64-unknown-elf-gcc"
CFLAGS = [f"-march={ISA}", "-mabi=ilp32", "-nostdlib", "-nostartfiles", "-static"]
LDFLAGS = ["-T", str(LINK_LD), "-Wl,--no-warn-rwx-segments"]

# Register numbers used by the generated code.
RD_READ = 6  # t1: plain reads
RD_ONES = 29  # t4: read back after writing all-ones
RD_ZERO = 30  # t5: read back after writing zero
RS_ONES = 28  # t3: holds all-ones for the write

NAMES = {
    0x300: "mstatus",
    0x301: "misa",
    0x302: "medeleg",
    0x303: "mideleg",
    0x304: "mie",
    0x305: "mtvec",
    0x306: "mcounteren",
    0x30A: "menvcfg",
    0x310: "mstatush",
    0x31A: "menvcfgh",
    0x320: "mcountinhibit",
    0x340: "mscratch",
    0x341: "mepc",
    0x342: "mcause",
    0x343: "mtval",
    0x344: "mip",
    0x7A0: "tselect",
    0x7A1: "tdata1",
    0x7A2: "tdata2",
    0x7A3: "tdata3",
    0x7A4: "tinfo",
    0x7A5: "tcontrol",
    0x7A8: "mcontext",
    0xB00: "mcycle",
    0xB02: "minstret",
    0xB80: "mcycleh",
    0xB82: "minstreth",
    0xC00: "cycle",
    0xC01: "time",
    0xC02: "instret",
    0xF11: "mvendorid",
    0xF12: "marchid",
    0xF13: "mimpid",
    0xF14: "mhartid",
    0xF15: "mconfigptr",
}
for _n in range(3, 32):
    NAMES[0x320 + _n] = f"mhpmevent{_n}"
    NAMES[0xB00 + _n] = f"mhpmcounter{_n}"
    NAMES[0xB80 + _n] = f"mhpmcounter{_n}h"
for _n in range(16):
    NAMES[0x3A0 + _n] = f"pmpcfg{_n}"
for _n in range(64):
    NAMES[0x3B0 + _n] = f"pmpaddr{_n}"

TRAILER = [
    "    li t0, 1",
    "    la t1, tohost",
    "    sw t0, 0(t1)",
    "1:  j 1b",
    "    .align 2",
    "handler:",
    "    csrr t0, mepc",
    "    addi t0, t0, 4",
    "    csrw mepc, t0",
    "    mret",
    '    .section .tohost,"aw",@progbits',
    "    .align 6",
    "    .globl tohost",
    "tohost: .dword 0",
    "    .globl fromhost",
    "fromhost: .dword 0",
]
HEADER = ['    .section .text.init,"ax",@progbits', "    .globl _start", "_start:"]


def sweep_program() -> str:
    lines = HEADER + ["    la t0, handler", "    csrw mtvec, t0"]
    lines += [f"    csrr t1, {a:#x}" for a in range(4096)]
    return "\n".join(lines + TRAILER) + "\n"


def mask_program(csrs: list[int]) -> str:
    # First reads come before mtvec is set, so they must not trap: only CSRs
    # that exist are read here.
    lines = HEADER + [f"    csrr t1, {a:#x}" for a in csrs]
    lines += ["    la t0, handler", "    csrw mtvec, t0"]
    # mtvec goes last, so the handler stays reachable while other CSRs are written.
    for a in [c for c in csrs if c != 0x305] + [0x305]:
        lines += [
            f"    csrr s2, {a:#x}",
            "    li t3, -1",
            f"    csrw {a:#x}, t3",
            f"    csrr t4, {a:#x}",
            f"    csrw {a:#x}, zero",
            f"    csrr t5, {a:#x}",
            f"    csrw {a:#x}, s2",
        ]
    return "\n".join(lines + TRAILER) + "\n"


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kwargs)


def build_and_run(src: str, work: Path, name: str) -> list[tuple[int, str]]:
    asm = work / f"{name}.S"
    elf = work / f"{name}.elf"
    log = work / f"{name}.log"
    asm.write_text(src)
    run([CC, *CFLAGS, *LDFLAGS, "-o", str(elf), str(asm)])
    run(["spike", *SPIKE_FLAGS, "-l", "--log-commits", f"--log={log}", str(elf)], timeout=300)
    commits = []
    pattern = re.compile(r"core\s+0: 3 0x[0-9a-f]+ \(0x([0-9a-f]+)\)(.*)")
    for line in log.read_text().splitlines():
        m = pattern.match(line)
        if m:
            commits.append((int(m.group(1), 16), m.group(2)))
    return commits


def csr_fields(insn: int) -> tuple[int, int, int, int] | None:
    """Return (funct3, rd, rs1, csr) for a CSR instruction, else None."""
    if insn & 0x7F != 0x73:
        return None
    return (insn >> 12) & 7, (insn >> 7) & 31, (insn >> 15) & 31, insn >> 20


def rd_value(rest: str, rd: int) -> str:
    m = re.search(rf"x{rd}\s+0x([0-9a-f]+)", rest)
    return m.group(1) if m else "?"


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        existing = []
        for insn, _ in build_and_run(sweep_program(), work, "sweep"):
            f = csr_fields(insn)
            if f and f[0] == 2 and f[1] == RD_READ and f[2] == 0:
                existing.append(f[3])
        existing = sorted(set(existing))

        first, ones, zero, wrote = {}, {}, {}, set()
        for insn, rest in build_and_run(mask_program(existing), work, "masks"):
            f = csr_fields(insn)
            if not f:
                continue
            funct3, rd, rs1, csr = f
            if funct3 == 2 and rs1 == 0:
                if rd == RD_READ and csr not in first:
                    first[csr] = rd_value(rest, rd)
                elif rd == RD_ONES:
                    ones[csr] = rd_value(rest, rd)
                elif rd == RD_ZERO:
                    zero[csr] = rd_value(rest, rd)
            elif funct3 == 1 and rs1 == RS_ONES:
                wrote.add(csr)

    spike_src = Path(os.environ.get("TOOLS_DIR", Path.home() / "tools")) / "src" / "riscv-isa-sim"
    commit = run(["git", "-C", str(spike_src), "rev-parse", "HEAD"]).stdout.strip()
    print("# Spike CSR map. Generated by scripts/spike_csr_probe.py; do not edit.")
    print(f"# spike source commit: {commit}")
    print(f"# spike flags: {' '.join(SPIKE_FLAGS)}")
    print(f"# {len(existing)} of 4096 CSR addresses exist; all others raise illegal instruction.")
    print("# first: value at the first read (before any trap; counters have advanced).")
    print("# -1 / 0: value read back after writing all-ones / zero. write: 'trap' if the")
    print("# write raised illegal instruction (the value was then left unchanged).")
    print()
    print(f"{'addr':6} {'name':16} {'first':9} {'-1':9} {'0':9} write")
    for a in existing:
        name = NAMES.get(a, "?")
        print(
            f"{a:#05x}  {name:16} {first.get(a, '?'):9} {ones.get(a, '?'):9} "
            f"{zero.get(a, '?'):9} {'ok' if a in wrote else 'trap'}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

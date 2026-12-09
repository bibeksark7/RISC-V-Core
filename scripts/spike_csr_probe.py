"""Measure the CSR map of the pinned Spike in the core's configuration.

Builds two bare-metal programs and runs them on Spike with a commit log:
  1. Read every CSR address 0x000-0xFFF; a trap handler skips the ones that trap.
  2. For every CSR that exists: read it before any trap has happened (first-read
     value), then write all-ones and read back, write zero and read back, write
     each of a fixed set of patterns (two alternating, the rest seeded random)
     and read back, and restore it.

The report lists, for each existing CSR, the first-read value, the value after
the all-ones and zero writes, whether the write trapped, and whether every
pattern read back as a bitwise model predicts: bits that followed both the
all-ones and the zero write follow the pattern, and the other bits keep the
value they showed. A CSR whose legalization is not bitwise (WARL fields that
depend on the whole value) is marked and its pattern results are listed.
spec.md section 4 is based on it. The output has no dates and no absolute
paths, so it can be regenerated and compared.

The script refuses to run if the Spike source tree has uncommitted changes,
because the report would then not describe the recorded commit, and it records
the sha256 of the spike binary it ran.

Usage (spike and riscv64-unknown-elf-gcc on PATH, for example after
`source scripts/tool_env.sh`):
    python scripts/spike_csr_probe.py > reports/spike_csr_map.txt
"""

import hashlib
import os
import random
import re
import shutil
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
RD_PATTERN = 31  # t6: read back after writing a pattern

# Patterns written after all-ones and zero: two alternating ones, then seeded
# random ones. The seed is fixed so the report is reproducible.
PATTERN_SEED = 1
PATTERN_COUNT = 8
_rng = random.Random(PATTERN_SEED)
PATTERNS = [0x5555_5555, 0xAAAA_AAAA] + [_rng.getrandbits(32) for _ in range(PATTERN_COUNT - 2)]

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
        ]
        for pat in PATTERNS:
            lines += [f"    li t3, {pat:#x}", f"    csrw {a:#x}, t3", f"    csrr t6, {a:#x}"]
        lines += [f"    csrw {a:#x}, s2"]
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


def spike_tree_commit(spike_src: Path) -> str:
    """Return the Spike source commit; fail if the tree has uncommitted changes."""
    status = run(["git", "-C", str(spike_src), "status", "--porcelain"]).stdout
    if status.strip():
        sys.exit(f"spike source tree has uncommitted changes:\n{status}")
    return run(["git", "-C", str(spike_src), "rev-parse", "HEAD"]).stdout.strip()


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def bitwise_ok(ones: str, zero: str, results: list[str]) -> bool:
    """True if every pattern read back as the bitwise model predicts."""
    if ones == "?" or zero == "?" or len(results) != len(PATTERNS) or "?" in results:
        return False
    o, z = int(ones, 16), int(zero, 16)
    follow = o & ~z & 0xFFFF_FFFF
    stuck_one = o & z
    return all(
        int(r, 16) == (p & follow) | stuck_one for p, r in zip(PATTERNS, results, strict=True)
    )


def main() -> int:
    spike_src = Path(os.environ.get("TOOLS_DIR", Path.home() / "tools")) / "src" / "riscv-isa-sim"
    commit = spike_tree_commit(spike_src)
    spike_bin = shutil.which("spike")
    if spike_bin is None:
        sys.exit("spike not found on PATH")
    spike_sha = sha256_of(Path(spike_bin))

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        existing = []
        for insn, _ in build_and_run(sweep_program(), work, "sweep"):
            f = csr_fields(insn)
            if f and f[0] == 2 and f[1] == RD_READ and f[2] == 0:
                existing.append(f[3])
        existing = sorted(set(existing))

        first, ones, zero, wrote = {}, {}, {}, set()
        patterns: dict[int, list[str]] = {}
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
                elif rd == RD_PATTERN:
                    patterns.setdefault(csr, []).append(rd_value(rest, rd))
            elif funct3 == 1 and rs1 == RS_ONES:
                wrote.add(csr)

    print("# Spike CSR map. Generated by scripts/spike_csr_probe.py; do not edit.")
    print(f"# spike source commit: {commit} (clean tree)")
    print(f"# spike binary sha256: {spike_sha}")
    print(f"# spike flags: {' '.join(SPIKE_FLAGS)}")
    print(f"# {len(existing)} of 4096 CSR addresses exist; all others raise illegal instruction.")
    print("# first: value at the first read (before any trap; counters have advanced).")
    print("# -1 / 0: value read back after writing all-ones / zero. write: 'trap' if the")
    print("# write raised illegal instruction (the value was then left unchanged).")
    print(f"# patterns: {' '.join(f'{p:08x}' for p in PATTERNS)} (seed {PATTERN_SEED})")
    print("# bitwise: 'yes' if every pattern read back as (pattern & follow) | stuck_one,")
    print("# where follow = bits set by -1 and clear after 0, stuck_one = bits set after")
    print("# both; 'NO' otherwise (results listed below the table).")
    print()
    print(f"{'addr':6} {'name':16} {'first':9} {'-1':9} {'0':9} {'write':6} bitwise")
    odd = []
    for a in existing:
        name = NAMES.get(a, "?")
        ok = bitwise_ok(ones.get(a, "?"), zero.get(a, "?"), patterns.get(a, []))
        if not ok:
            odd.append(a)
        print(
            f"{a:#05x}  {name:16} {first.get(a, '?'):9} {ones.get(a, '?'):9} "
            f"{zero.get(a, '?'):9} {'ok' if a in wrote else 'trap':6} {'yes' if ok else 'NO'}"
        )
    if odd:
        print()
        print("# Pattern read-backs of CSRs that are not bitwise:")
        for a in odd:
            got = " ".join(patterns.get(a, []))
            print(f"{a:#05x}  {NAMES.get(a, '?'):16} {got}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

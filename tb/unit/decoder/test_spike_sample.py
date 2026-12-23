"""Checks the Python instruction model against Spike on random instructions.

The block tests compare the RTL with this model, so a misreading of the ISA in
both would go unnoticed. Here Spike executes each instruction once, from random
register values, and the trap, next PC, register result and memory access must
be what the model predicts. That covers the decode table (legality, register
numbers, immediates) and the ALU, branch and multiply/divide models.
"""

import os
import random
import re
import subprocess
from collections import Counter

import pytest
import rv32_model
from rv32_model import M32, TABLE, alu, branch, decode, insn_bits, muldiv, sext
from unit_util import ROOT

HARNESS = ROOT / "tb" / "harness"
SPIKE_EXEC = ROOT / "build" / "harness" / "spike_exec"
RAM, RAM_BYTES = 0x8000_0000, 0x1_0000  # as in spike_exec.cpp
PC, HANDLER = RAM + 0x8000, RAM + 0x100
SAMPLES = 40000
CORNERS = [0, 1, 2, 31, 32, 0x7FFF_FFFF, 0x8000_0000, 0xFFFF_FFFE, 0xFFFF_FFFF]
SIZES = {"b": 1, "h": 2, "w": 4}

LOAD, STORE = 1, 2


def existing_csrs() -> set[int]:
    """The CSRs of the pinned Spike, from the committed probe report."""
    text = (ROOT / "reports" / "spike_csr_map.txt").read_text()
    return {int(a, 16) for a in re.findall(r"^0x([0-9a-f]{3}) ", text, re.MULTILINE)}


CSRS = existing_csrs()


def trap(cause: int, tval: int) -> dict:
    return {"trap": (cause, tval), "next": HANDLER, "rd": (0, 0), "mem": (0, 0, 0)}


def predict(word: int, x: list[int], mem_word: int) -> dict:
    """What the instruction does. rd is (register, value), or (register, None)
    for a CSR read, whose value is checked elsewhere (CSR-1)."""
    i = decode(word)
    a, b, name = x[i.rs1], x[i.rs2], i.name
    out = {"trap": None, "next": PC + 4, "rd": (0, 0), "mem": (0, 0, 0)}

    def result(value: int | None) -> dict:
        return out | {"rd": (i.rd, value) if i.rd else (0, 0)}

    if name == "illegal":
        return trap(2, insn_bits(word))
    if name == "ecall":
        return trap(11, 0)
    if name == "ebreak":
        return trap(3, PC)
    if name == "mret":
        return out | {"next": 0}  # mepc after reset
    if name in ("fence", "fence.i", "wfi"):
        return out
    if name.startswith("csrr"):
        if i.csr not in CSRS or (i.csr_write and i.csr >> 10 == 3):
            return trap(2, word)
        return result(None)
    if name == "lui":
        return result(i.imm)
    if name == "auipc":
        return result((PC + i.imm) & M32)
    if name in ("jal", "jalr"):
        target = ((PC if name == "jal" else a) + i.imm) & M32
        target &= ~int(name == "jalr")
        return trap(0, target) if target & 3 else result(PC + 4) | {"next": target}
    if name.startswith("b"):
        target = (PC + i.imm) & M32
        if not branch(name, a, b):
            return out
        return trap(0, target) if target & 3 else out | {"next": target}
    if name[0] in "ls" and name[1:].removesuffix("u") in SIZES:
        size, addr = SIZES[name[1]], (a + i.imm) & M32
        store = name[0] == "s"
        if addr % size:
            return trap(6 if store else 4, addr)
        if not RAM <= addr < RAM + RAM_BYTES:
            return trap(7 if store else 5, addr)
        if store:
            return out | {"mem": (STORE, addr, size)}
        value = mem_word >> 8 * (addr & 3) & ((1 << 8 * size) - 1)
        value = value if name.endswith("u") else sext(value, 8 * size)
        return result(value) | {"mem": (LOAD, addr, size)}
    if name in ("mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"):
        return result(muldiv(name, a, b))
    base = "sltu" if name == "sltiu" else name.removesuffix("i")
    return result(alu(base, a, i.imm if name != base else b))


def random_word(rng: random.Random) -> int:
    """One in four is a plain random word; the others are close to a legal
    encoding: a table entry with random operands, sometimes with a bit flipped."""
    if rng.random() < 0.25:
        return rng.getrandbits(32)
    _, mask, match, form = rng.choice(TABLE)
    word = match | rng.getrandbits(32) & ~mask
    if form in ("CSR", "CSRI") and rng.random() < 0.7:
        word = word & 0xFFFFF | rng.choice(sorted(CSRS)) << 20
    return word ^ 1 << rng.randrange(32) if rng.random() < 0.3 else word


def random_case(rng: random.Random) -> tuple[int, list[int], int, int]:
    word = random_word(rng)
    x = [0] + [
        rng.choice(CORNERS) if rng.random() < 0.3 else rng.getrandbits(32) for _ in range(31)
    ]
    i = decode(word)
    addr = (x[i.rs1] + i.imm) & M32
    if i.name in ("lb", "lh", "lw", "lbu", "lhu", "sb", "sh", "sw") and i.rs1:
        # Mostly accesses in RAM, and mostly aligned.
        addr = RAM + rng.randrange(RAM_BYTES)
        if rng.random() < 0.7:
            addr &= ~3
        if rng.random() < 0.2:
            addr = RAM + rng.choice([-4, -1, 0, RAM_BYTES - 1, RAM_BYTES - 4, RAM_BYTES])
        x[i.rs1] = (addr - i.imm) & M32
    aligned = addr & ~3
    # The memory word goes to the accessed address, but not over the instruction.
    if not RAM <= aligned < RAM + RAM_BYTES or aligned in (PC, PC + 4):
        aligned = RAM
        if addr & ~3 in (PC, PC + 4):
            x[i.rs1] = (RAM - i.imm) & M32
    return word, x, aligned, rng.getrandbits(32)


def run_spike(cases: list) -> list[dict]:
    lines = [" ".join(f"{v:x}" for v in (word, *x[1:], addr, mem)) for word, x, addr, mem in cases]
    r = subprocess.run(
        [SPIKE_EXEC], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=120
    )
    assert r.returncode == 0, r.stderr
    out = []
    for line in r.stdout.splitlines():
        t, cause, tval, pc, rd, value, access, at, size = (int(v, 16) for v in line.split())
        out.append(
            {"trap": (cause, tval) if t else None, "next": pc, "rd": (rd, value),
             "mem": (access, at, size)}
        )  # fmt: skip
    assert len(out) == len(cases)
    return out


@pytest.fixture(scope="module")
def sample() -> tuple[int, list, list[dict]]:
    subprocess.run(["make", "-s", "-C", str(HARNESS), "spike_exec"], check=True)
    seed = int(os.environ.get("UNIT_SEED", "1"), 0)
    rng = random.Random(seed)
    cases = [random_case(rng) for _ in range(SAMPLES)]
    return seed, cases, run_spike(cases)


def differences(cases: list, spike: list[dict]) -> list[str]:
    found = []
    for (word, x, _, mem), got in zip(cases, spike, strict=True):
        want = predict(word, x, mem)
        if want["rd"][1] is None:
            want["rd"] = (want["rd"][0], got["rd"][1])
        if want != got:
            found.append(f"{word:08x} ({decode(word).name}): model {want}, Spike {got}")
    return found


def test_model_matches_spike(sample):
    seed, cases, spike = sample
    names = Counter(decode(word).name for word, *_ in cases)
    traps = Counter(r["trap"][0] for r in spike if r["trap"])
    found = differences(cases, spike)
    print(f"spike sample: UNIT_SEED={seed}: {len(cases)} instructions, {len(found)} differences")
    print(f"  {len(names) - 1} legal instructions, each at least "
          f"{min(v for k, v in names.items() if k != 'illegal')} times; "
          f"{names['illegal']} illegal words")  # fmt: skip
    print("  traps by cause: " + ", ".join(f"{c}: {n}" for c, n in sorted(traps.items())))
    assert not found, "\n".join(found[:10])
    assert set(names) == {e[0] for e in TABLE} | {"illegal"}
    assert set(traps) == {0, 2, 3, 4, 5, 6, 7, 11}


def test_wrong_table_entry_is_found(sample, monkeypatch):
    """A table that accepts SLLI with shamt[5] set must not match Spike."""
    _, cases, spike = sample
    table = [("slli", 0xFC00_707F, m, f) if n == "slli" else (n, k, m, f) for n, k, m, f in TABLE]
    monkeypatch.setattr(rv32_model, "TABLE", table)
    found = differences(cases, spike)
    print(f"  wrong SLLI entry: {len(found)} differences, first: {found[0] if found else None}")
    assert found and all("(slli)" in f for f in found)

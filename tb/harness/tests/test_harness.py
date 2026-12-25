"""Harness tests on the stub core (verification plan INF-1 to INF-4, INF-8).

Every run is also checked against Spike in lockstep, except where a test
breaks the stub's output on purpose to test something else (--no-cosim);
test_cosim.py tests the checker itself.

Needs Verilator, riscv64-unknown-elf-gcc and binutils on PATH (for example
after `source scripts/tool_env.sh`), and Spike in $TOOLS_DIR/spike. Run with
`make -C tb/harness test`.
"""

import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from harness_util import (
    ARCH,
    BUILD,
    CROSS,
    LINK,
    MAKE_SEQ,
    PROFILES,
    RISCV_TESTS,
    ROOT,
    STATUS,
    STUB_PROG,
    build_elf,
    run,
    vtb,
)


@dataclass
class StubProgram:
    elf: Path
    seq: Path
    end: str
    console: str

    def trace(self, nret: int) -> list[str]:
        return (self.seq.parent / f"trace-nret{nret}.txt").read_text().splitlines()


@pytest.fixture(scope="session")
def stub_programs(tmp_path_factory) -> dict[str, StubProgram]:
    """Build every stub program variant and its replay sequence."""
    variants = {
        "pass": [],
        "exit3": ["-DEXIT_CODE=3"],
        "bad-device": ["-DBAD_DEVICE"],
        "bad-syscall": ["-DBAD_SYSCALL"],
        "huge-len": ["-DHUGE_LEN"],
        "bus-error": ["-DBUS_ERROR"],
        "loop": ["-DLOOP"],
    }
    out = {}
    for name, defines in variants.items():
        d = tmp_path_factory.mktemp(f"stub-{name}")
        elf = d / "prog.elf"
        build_elf(STUB_PROG, elf, *defines)
        r = run([sys.executable, "-I", MAKE_SEQ, elf, d / "seq"])
        assert r.returncode == 0, r.stderr
        end, _, console = (d / "seq" / "expect.txt").read_text().partition("\nconsole:\n")
        out[name] = StubProgram(elf, d / "seq" / "seq.hex", end, console)
    return out


def run_stub(prog: StubProgram, nret: int, tmp_path: Path, *extra) -> tuple:
    trace = tmp_path / f"trace-{nret}.txt"
    r = run([vtb(nret), "--trace", trace, *extra, prog.elf, f"+stub_seq={prog.seq}"])
    lines = trace.read_text().splitlines() if trace.exists() else []
    return r, lines


# ------------------------------------------------------------------ INF-1


@pytest.fixture(scope="session")
def real_elfs(tmp_path_factory, stub_programs) -> dict[str, Path]:
    """The project hello-world, a riscv-tests program and the stub program."""
    d = tmp_path_factory.mktemp("elfs")
    r = run(["make", "-s", "-C", ROOT / "sw/hello", f"BUILD={d / 'hello'}", "all"])
    assert r.returncode == 0, r.stderr
    add = d / "rv32ui-p-add.elf"
    r = run(
        [CROSS + "gcc", *ARCH, *LINK, "-mcmodel=medany", "-fvisibility=hidden"]
        + ["-I", RISCV_TESTS / "env/p", "-I", RISCV_TESTS / "isa/macros/scalar"]
        + ["-T", RISCV_TESTS / "env/p/link.ld", "-o", add, RISCV_TESTS / "isa/rv32ui/add.S"]
    )
    assert r.returncode == 0, r.stderr
    return {
        "hello": d / "hello" / "hello.elf",
        "rv32ui-p-add": add,
        "stub": stub_programs["pass"].elf,
    }


def binutils_layout(elf: Path) -> list[str]:
    """The layout --load-only should print, computed with readelf and nm."""
    hdr = run([CROSS + "readelf", "-hW", elf]).stdout
    entry = int(re.search(r"Entry point address:\s+(0x[0-9a-f]+)", hdr).group(1), 16)
    syms = {}
    for line in run([CROSS + "nm", elf]).stdout.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] in ("tohost", "fromhost"):
            syms[parts[2]] = int(parts[0], 16)
    out = [f"entry {entry:08x}", f"tohost {syms['tohost']:08x}", f"fromhost {syms['fromhost']:08x}"]
    pat = r"^\s*LOAD\s+0x[0-9a-f]+\s+0x[0-9a-f]+\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+)"
    for line in run([CROSS + "readelf", "-lW", elf]).stdout.splitlines():
        m = re.match(pat, line)
        if m and int(m.group(3), 16) != 0:
            paddr, filesz, memsz = (int(g, 16) for g in m.groups())
            out.append(f"segment {paddr:08x} filesz {filesz:08x} memsz {memsz:08x}")
    return out


@pytest.mark.parametrize("name", ["hello", "rv32ui-p-add", "stub"])
def test_loader_matches_binutils(real_elfs, name):
    r = run([vtb(1), "--load-only", real_elfs[name]])
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == binutils_layout(real_elfs[name])


def asm_elf(tmp_path: Path, name: str, body: str, *flags: str, march: list | None = None) -> Path:
    """Build a minimal program: _start plus whatever `body` adds."""
    src = tmp_path / f"{name}.S"
    src.write_text(
        '    .section .text.init, "ax", @progbits\n    .globl _start\n_start:\n    j _start\n'
        + body
    )
    elf = tmp_path / f"{name}.elf"
    r = run(
        [CROSS + "gcc", *(march or ARCH), *LINK, "-T", ROOT / "sw/common/link.ld", *flags]
        + ["-o", elf, src]
    )
    assert r.returncode == 0, r.stderr
    return elf


HTIF_OK = """
    .section .tohost, "aw", @progbits
    .align 6
    .globl tohost
tohost: .dword 0
    .globl fromhost
fromhost: .dword 0
"""


def patched(src: Path, dst: Path, offset: int, data: bytes) -> Path:
    b = bytearray(src.read_bytes())
    b[offset : offset + len(data)] = data
    dst.write_bytes(bytes(b))
    return dst


def test_loader_accepts_minimal_program(tmp_path):
    r = run([vtb(1), "--load-only", asm_elf(tmp_path, "ok", HTIF_OK)])
    assert r.returncode == 0, r.stderr


BAD_ELFS = {
    "not an ELF": "not an ELF file",
    "truncated": "truncated file",
    "64-bit": "not a 32-bit ELF file",
    "big-endian": "not a little-endian ELF file",
    "relocatable": "not an executable",
    "not RISC-V": "not a RISC-V file",
    "entry not the reset PC": "is not the reset PC 0x80000000",
    "no tohost": "symbol tohost not found",
    "no fromhost": "symbol fromhost not found",
    "tohost misaligned": "is not 8-byte aligned",
    "segment outside RAM": "is not inside RAM",
    "tohost outside RAM": "is not in RAM",
}


def make_bad_elf(case: str, tmp_path: Path, good: Path) -> Path:
    bad = tmp_path / "bad.elf"
    if case == "not an ELF":
        bad.write_text("this is text\n" * 10)
    elif case == "truncated":
        bad.write_bytes(good.read_bytes()[:60])
    elif case == "64-bit":
        return asm_elf(tmp_path, "rv64", HTIF_OK, march=["-march=rv64i", "-mabi=lp64"])
    elif case == "big-endian":
        patched(good, bad, 5, b"\x02")
    elif case == "relocatable":
        patched(good, bad, 16, b"\x01\x00")
    elif case == "not RISC-V":
        patched(good, bad, 18, b"\x3e\x00")
    elif case == "entry not the reset PC":
        return asm_elf(tmp_path, "entry", HTIF_OK + "    .text\n    .globl e\ne: j e\n", "-Wl,-e,e")
    elif case in ("no tohost", "no fromhost"):
        sym = case.split()[1]
        r = run([CROSS + "objcopy", f"--strip-symbol={sym}", good, bad])
        assert r.returncode == 0, r.stderr
    elif case == "tohost misaligned":
        body = HTIF_OK.replace(".globl tohost\n", ".word 0\n    .globl tohost\n")
        return asm_elf(tmp_path, "misaligned", body)
    elif case == "segment outside RAM":
        body = HTIF_OK + '    .section .extra, "aw", @progbits\n    .word 1\n'
        return asm_elf(tmp_path, "outside", body, "-Wl,--section-start=.extra=0x70000000")
    elif case == "tohost outside RAM":
        body = HTIF_OK.replace(".section .tohost", ".section .faraway")
        return asm_elf(tmp_path, "faraway", body, "-Wl,--section-start=.faraway=0x70000000")
    return bad


@pytest.mark.parametrize("case", list(BAD_ELFS))
def test_loader_rejects(tmp_path, case):
    good = asm_elf(tmp_path, "good", HTIF_OK)
    r = run([vtb(1), "--load-only", make_bad_elf(case, tmp_path, good)])
    assert r.returncode == STATUS["error"], r.stdout + r.stderr
    assert BAD_ELFS[case] in r.stderr


# ------------------------------------------------------------------ INF-2


def test_memory_model_unit():
    r = run([BUILD / "test_mem_port"])
    assert r.returncode == 0, r.stdout
    lines = r.stdout.splitlines()
    assert lines[-1] == "ALL PASS"
    # Every deliberate model fault and every protocol violation was exercised.
    assert sum(line.startswith("PASS  checks catch") for line in lines) == 8
    assert sum(line.startswith("PASS  model rejects") for line in lines) == 14
    assert sum(line.startswith("PASS  model accepts") for line in lines) == 1
    assert sum(line.startswith("PASS  traffic") for line in lines) == 16
    assert sum(line.startswith("PASS  memory bounds") for line in lines) == 9


# ------------------------------------------------------- INF-3 and INF-4


@pytest.mark.parametrize("nret", [1, 2])
@pytest.mark.parametrize("profile", list(PROFILES))
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_stub_trace_and_console(stub_programs, tmp_path, nret, profile, seed):
    prog = stub_programs["pass"]
    assert prog.end == "exit 0"
    r, trace = run_stub(prog, nret, tmp_path, "--seed", seed, *PROFILES[profile])
    assert r.returncode == STATUS["pass"], r.stderr
    assert r.stdout == prog.console == "stub ok\n"
    assert trace == prog.trace(nret)
    assert "PASS exit code 0 after" in r.stderr
    assert f"{len(trace)} instructions retired" in r.stderr
    assert f"cosim compared {len(trace)} packets" in r.stderr


def test_two_channel_cycles_are_exercised(stub_programs):
    """The NRET = 2 sequence retires most records in pairs, channel 0 first."""
    trace = stub_programs["pass"].trace(2)
    ch1 = [i for i, line in enumerate(trace) if " ch1 " in line]
    assert len(ch1) >= len(trace) // 3
    assert all(f"#{i - 1} ch0 " in trace[i - 1] for i in ch1)


@pytest.mark.parametrize("nret", [1, 2])
def test_exit_code_reported_as_failure(stub_programs, tmp_path, nret):
    prog = stub_programs["exit3"]
    r, trace = run_stub(prog, nret, tmp_path)
    assert r.returncode == STATUS["fail"], r.stderr
    assert "FAIL exit code 3" in r.stderr
    assert r.stdout == "stub ok\n"
    assert trace == prog.trace(nret)


@pytest.mark.parametrize(
    ("variant", "message"),
    [
        ("bad-device", "HTIF: unsupported HTIF device command: tohost = 0x100000001"),
        ("bad-syscall", "HTIF: unsupported HTIF syscall 93"),
        ("huge-len", ", +0xfffffffffffffff8) is outside RAM"),
        ("bus-error", "bus error: access at 0x7ffffff0 is outside RAM"),
    ],
)
def test_fatal_harness_errors(stub_programs, tmp_path, variant, message):
    prog = stub_programs[variant]
    assert prog.end.startswith("error")
    # A store outside RAM retires on the stub but faults on Spike, so with
    # co-simulation the run would stop at the mismatch before the store
    # reaches the memory model. The bus-error check is tested without it.
    extra = ["--no-cosim"] if variant == "bus-error" else []
    r, _ = run_stub(prog, 1, tmp_path, *extra)
    assert r.returncode == STATUS["error"], r.stderr
    assert message in r.stderr
    assert "retired packets:" in r.stderr  # the last packets are printed


@pytest.mark.parametrize("nret", [1, 2])
def test_order_gap_is_caught(stub_programs, tmp_path, nret):
    r, _ = run_stub(stub_programs["pass"], nret, tmp_path, "+stub_fault=order_skip")
    assert r.returncode == STATUS["error"], r.stderr
    assert "has rvfi_order 4, expected 3" in r.stderr


def test_order_assertion_fires(stub_programs, tmp_path):
    """SVA-2 checks the order too. The harness's own check stops the run first
    and completes the clock edge, so the assertion's message is printed."""
    r, _ = run_stub(stub_programs["pass"], 1, tmp_path, "+stub_fault=order_skip")
    assert r.returncode == STATUS["error"], r.stderr
    assert "SVA-2: rvfi_order does not increase by one" in r.stdout


def test_contiguity_assertion_fires(stub_programs, tmp_path):
    r, _ = run_stub(stub_programs["pass"], 2, tmp_path, "+stub_fault=channel_gap")
    assert r.returncode == STATUS["error"], r.stderr
    assert "SVA-2: valid channels are not contiguous from channel 0" in r.stdout


def test_channel_gap_is_caught(stub_programs, tmp_path):
    r, _ = run_stub(stub_programs["pass"], 2, tmp_path, "+stub_fault=channel_gap")
    assert r.returncode == STATUS["error"], r.stderr
    assert "valid channels 0x2 are not contiguous from channel 0" in r.stderr


@pytest.mark.parametrize("nret", [1, 2])
def test_trace_comparison_catches_a_wrong_field(stub_programs, tmp_path, nret):
    prog = stub_programs["pass"]
    # Without co-simulation: this tests the trace, not the checker.
    r, trace = run_stub(prog, nret, tmp_path, "--no-cosim", "+stub_fault=rd_flip")
    assert r.returncode == STATUS["pass"], r.stderr
    want = prog.trace(nret)
    diff = [i for i, (a, b) in enumerate(zip(trace, want, strict=True)) if a != b]
    assert diff == [2]


# ------------------------------------------------------------------ INF-8


@pytest.mark.parametrize("nret", [1, 2])
def test_timeout(stub_programs, tmp_path, nret):
    prog = stub_programs["loop"]
    assert prog.end == "limit"
    r, _ = run_stub(prog, nret, tmp_path, "--max-cycles", "3000")
    assert r.returncode == STATUS["timeout"], r.stderr
    assert "TIMEOUT cycle limit 3000 reached after 3000 cycles" in r.stderr
    assert r.stdout == "stub ok\n"


# ------------------------------------------------------------------ INF-9


def test_ram_size_must_match_the_core(stub_programs, tmp_path):
    """The stub-fixed-ram build stands for a core with a PMA table: its RAM
    size is fixed at 16 MiB when it is built (spec 11.5)."""
    prog = stub_programs["pass"]
    cmd = [BUILD / "stub-fixed-ram" / "Vtb", prog.elf, f"+stub_seq={prog.seq}"]
    for extra in ([], ["--ram-bytes", str(16 << 20)]):
        r = run([*cmd, *extra])
        assert r.returncode == STATUS["pass"], r.stderr
    for size in (8 << 20, 32 << 20):
        r = run([*cmd, "--ram-bytes", str(size)])
        assert r.returncode == STATUS["error"], r.stderr
        assert f"--ram-bytes {size} differs from the core's RAM size, 16777216" in r.stderr
        assert r.stdout == ""  # rejected before the run starts


# ------------------------------------------------------------- options


@pytest.mark.parametrize(
    "args",
    [
        ["--imem-lat", "0:2"],
        ["--dmem-lat", "3:2"],
        ["--imem-ready", "0"],
        ["--max-cycles", "-5"],
        ["--bogus"],
    ],
)
def test_bad_options_rejected(stub_programs, args):
    r = run([vtb(1), *args, stub_programs["pass"].elf])
    assert r.returncode == STATUS["error"]
    assert "harness: ERROR" in r.stderr


def test_coverage_needs_a_coverage_build(stub_programs, tmp_path):
    r = run([vtb(1), "--coverage", tmp_path / "coverage.dat", stub_programs["pass"].elf])
    assert r.returncode == STATUS["error"]
    assert "--coverage needs a build with coverage" in r.stderr
    assert not (tmp_path / "coverage.dat").exists()


def test_missing_program_rejected():
    r = run([vtb(1)])
    assert r.returncode == STATUS["error"]
    assert "no program given" in r.stderr

"""Tests of the system on chip in simulation (verification plan SOC-2).

The testbench has to find an error in each part of the system, so it also runs copies of the RTL
with one error each. scripts/soc_programs.py runs every benchmark; one of them runs here too.
"""

import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import benchmarks as bm
import pytest
import soc_programs as sp
from benchmarks import Job, Run
from conftest import ROOT, make
from soc_programs import SocJob, SocRun

SOC = "soc/soc_top.sv"
STATUS = {"pass": 0, "fail": 1, "timeout": 2, "error": 3, "mismatch": 4, "assertion": 5}


@dataclass(frozen=True)
class Error:
    """The run of io_test must end with this status and message."""

    name: str
    file: str  # path under rtl/
    old: str
    new: str
    status: str
    message: str

    @property
    def folder(self) -> Path:
        return ROOT / "build" / "soc" / "errors" / self.name

    @property
    def vsoc(self) -> Path:
        return self.folder / "soc" / "Vsoc"


ERRORS = [
    Error(
        "io_region_too_large",
        SOC,
        "32'h0000_2000",
        "32'h0000_4000",
        "assertion",
        "SOC-2: a data request outside both regions",
    ),
    Error(
        "ram_region_too_large",
        SOC,
        "32'(RAM_BYTES)",
        "32'(2 * RAM_BYTES)",
        "assertion",
        "SOC-2: a data request outside both regions",
    ),
    Error(
        "io_can_be_executed",
        SOC,
        "4'b1011",
        "4'b1111",
        "assertion",
        "SOC-2: a fetch request outside the RAM",
    ),
    Error(
        "units_swapped",
        SOC,
        "&& !dmem_req_addr[12];\n    assign output_select = "
        "dmem_req_valid && !dmem_req_addr[31] && dmem_req_addr[12];",
        "&& dmem_req_addr[12];\n    assign output_select = "
        "dmem_req_valid && !dmem_req_addr[31] && !dmem_req_addr[12];",
        "error",
        "ERROR the digits and LEDs show 00000000, written was",
    ),
    Error(
        "ram_answers_for_every_unit",
        SOC,
        "assign ram_select    = dmem_req_valid && dmem_req_addr[31];",
        "assign ram_select    = dmem_req_valid;",
        "assertion",
        "SOC-2: two units answer in the same cycle",
    ),
    Error(
        "bit_too_short",
        "soc/uart.sv",
        "4'd0} - 20'd1;",
        "4'd0} - 20'd2;",
        "error",
        "ERROR UART: byte 0: the line changes in cycle 351 of 352 of bit 0",
    ),
    Error(
        "halves_of_a_byte_swapped",
        "soc/uart.sv",
        "shift_q      <= thr_q;",
        "shift_q      <= {thr_q[3:0], thr_q[7:4]};",
        "error",
        "ERROR UART: received byte 0 is 244, written was 79",
    ),
    Error(
        "response_repeated",
        "soc/uart.sv",
        "rsp_valid_q <= i_req_valid;",
        "rsp_valid_q <= i_req_valid || (rsp_valid_q && !rst && rsp_rdata_q == 32'h0000_6000);",
        "assertion",
        "MEM-1: a data response without a request",
    ),
    Error(
        "wrong_byte_enable",
        "soc/soc_ram.sv",
        "if (i_dmem_req_wstrb[2]) ram",
        "if (i_dmem_req_wstrb[2] && i_dmem_req_wstrb[1]) ram",
        "mismatch",
        "MISMATCH",
    ),
    Error(
        "wrong_digit",
        "soc/board_output.sv",
        "o_digits    = value_q[23:0]",
        "o_digits    = {value_q[23:4], value_q[3:0] & 4'd7}",
        "error",
        "ERROR the digits and LEDs show",
    ),
]


def soc(vsoc: Path, *args: object) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(a) for a in (vsoc, *args)], capture_output=True, check=False, timeout=120
    )


def build(error: Error) -> None:
    rtl = error.folder / "rtl"
    shutil.rmtree(rtl, ignore_errors=True)
    shutil.copytree(ROOT / "rtl", rtl)
    text = (rtl / error.file).read_text()
    assert text.count(error.old) == 1, f"{error.name}: the text is not in {error.file} once"
    (rtl / error.file).write_text(text.replace(error.old, error.new))
    make("-C", ROOT / "tb/soc", f"BUILD={error.folder}", f"RTL={rtl}", "COPT=-O0", error.vsoc)


@pytest.fixture(scope="module")
def changed():
    with ThreadPoolExecutor(max_workers=int(os.environ.get("JOBS", "2"))) as pool:
        list(pool.map(build, ERRORS))


# --------------------------------------------------------------------- the system


@pytest.mark.parametrize("seed", sp.SEEDS)
def test_registers_and_address_map(seed):
    assert sp.simulate_io_test(sp.SPIKE_SOC, seed).errors == []


@pytest.mark.parametrize("kind", ["lockstep", "restart"])
@pytest.mark.parametrize("program", ["dhrystone", "statemate"])
def test_benchmark_is_the_same_as_on_the_harness(program, kind):
    run = sp.simulate_program(SocJob(program, kind), sp.SPIKE_SOC, sp.FAST_SOC)
    harness = bm.simulate(Job(program, "no-delay", False), bm.SPIKE_HARNESS, bm.FAST_HARNESS)
    assert sp.compare(program, run, harness) == []


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(changed, error):
    r = soc(error.vsoc, "--max-cycles", 200000, sp.IO_TEST)
    log = (r.stdout + r.stderr).decode("ascii", "replace")
    assert r.returncode == STATUS[error.status], log[-3000:]
    assert error.message in log, log[-3000:]


# ------------------------------------------------------------------- the programs


def test_program_must_fit(tmp_path):
    """The sum of code, both copies of .data, .bss and 8 KiB of stack, to the byte."""
    elf = tmp_path / "statemate.elf"

    def link(ram_bytes: int) -> subprocess.CompletedProcess:
        elf.unlink(missing_ok=True)
        command = ["make", "-s", "-C", bm.PROGRAMS, "PLATFORM=soc", f"BUILD={tmp_path}"]
        command += [f"RAM_BYTES={ram_bytes}", elf]
        return subprocess.run(
            [str(c) for c in command], capture_output=True, text=True, check=False
        )

    assert link(131072).returncode == 0
    symbols = {
        name: int(value, 16)
        for value, _, name in (
            line.split() for line in bm.output(f"{bm.CROSS}nm", str(elf)).splitlines()
        )
    }
    assert symbols["__data_start"] < symbols["__data_end"]
    copy_end = symbols["__data_copy"] + symbols["__data_end"] - symbols["__data_start"]
    assert symbols["__data_start"] >= copy_end
    needed = symbols["__bss_end"] - 0x80000000 + 8192
    assert link(needed).returncode == 0
    r = link(needed - 4)
    assert r.returncode != 0
    assert "the second copy of .data and the stack do not fit in RAM_BYTES" in r.stderr
    assert not elf.exists()


def test_ram_size_is_the_same_everywhere():
    """In the RTL, in the makefiles of the programs, and in the testbench."""
    found = {
        "rtl/soc/soc_top.sv": r"RAM_BYTES\s*= (\d+)",
        "rtl/soc/de10lite_top.sv": r"RAM_BYTES\s*= (\d+)",
        "sw/benchmarks/Makefile": r"RAM_BYTES \?= (\d+)",
        "sw/soc/Makefile": r"RAM_BYTES := (\d+)",
        "tb/soc/main.cpp": r"RAM_BYTES = (\d+)",
        "tb/sva/soc_sva.sv": r"RAM_BYTES = (\d+)",
    }
    sizes = {file: re.findall(regex, (ROOT / file).read_text()) for file, regex in found.items()}
    assert sizes == dict.fromkeys(found, ["131072"])


def test_restart_needs_a_cleared_bss(tmp_path):
    """Without the loop that clears .bss the first run passes, because the RAM is loaded with zeros,
    and the run after it differs."""
    for suffix in (".elf", ".hex"):
        shutil.copy(sp.BUILD / f"statemate{suffix}", tmp_path)
    words = (tmp_path / "statemate.hex").read_text().split()
    clear = words.index("0002a023")  # sw zero, 0(t0)
    assert words.count("0002a023") == 1 and clear < 40
    words[clear] = "00000013"  # nop
    (tmp_path / "statemate.hex").write_text("\n".join(words) + "\n")
    args = ("--no-cosim", "--max-cycles", bm.MAX_CYCLES)
    assert soc(sp.FAST_SOC, *args, tmp_path / "statemate.elf").returncode == 0
    r = soc(sp.FAST_SOC, *args, "--runs", 2, tmp_path / "statemate.elf")
    assert r.returncode in (STATUS["error"], STATUS["fail"], STATUS["timeout"]), r.stderr


# -------------------------------------------------- the comparison with the harness


@pytest.fixture(scope="module")
def good() -> tuple[SocRun, Run]:
    run = sp.simulate_program(SocJob("dhrystone", "restart"), sp.SPIKE_SOC, sp.FAST_SOC)
    harness = bm.simulate(Job("dhrystone", "no-delay", False), bm.SPIKE_HARNESS, bm.FAST_HARNESS)
    assert sp.compare("dhrystone", run, harness) == []
    return run, harness


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        (r"timed cycles=(\d)", "timed cycles=9", "the text differs from the harness"),
        (r"instructions=1(\d+) load", r"instructions=2\1 load", "the text differs"),
        (r"^bench: timed .*\n", "", "lines of text"),
        (r"Int_1_Loc: +5", "Int_1_Loc:           6", "Int_1_Loc is 6, should be 5"),
    ],
)
def test_other_text_is_an_error(good, old, new, error):
    run, harness = good
    text, count = re.subn(old, new, run.text, count=1, flags=re.MULTILINE)
    assert count == 1
    changed_run = SocRun(text, run.log, [], run.digits, run.cycles)
    errors = sp.compare("dhrystone", changed_run, harness)
    assert any(error in e for e in errors), errors


def test_other_digits_are_an_error(good):
    run, harness = good
    digits = f"{int(run.digits) + 1:06d}"
    changed_run = SocRun(run.text, run.log, [], digits, run.cycles)
    errors = sp.compare("dhrystone", changed_run, harness)
    assert errors == [f"the digits are {digits}, the result is {run.digits}"]


def test_failing_run_is_an_error(good):
    failed = SocRun(errors=["the run ends with FAIL"])
    assert sp.compare("dhrystone", failed, good[1]) == ["the run ends with FAIL"]


# ----------------------------------------------------------------------- options


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ([], "no program given"),
        (["--runs", "0", sp.IO_TEST], "--runs needs a number above 0"),
        (["--max-cycles"], "--max-cycles needs a number"),
        (["--trace", sp.IO_TEST], "unknown option"),
        (["/nonexistent.elf"], "cannot open"),
    ],
)
def test_bad_option(args, message):
    r = soc(sp.SPIKE_SOC, *args)
    assert r.returncode == STATUS["error"]
    assert message in r.stderr.decode()


def test_build_without_rvfi_needs_no_cosim():
    r = soc(sp.FAST_SOC, sp.IO_TEST)
    assert r.returncode == STATUS["error"]
    assert b"no RVFI port" in r.stderr


def test_cycle_limit():
    r = soc(sp.SPIKE_SOC, "--max-cycles", 1000, sp.IO_TEST)
    assert r.returncode == STATUS["timeout"]
    assert b"TIMEOUT cycle limit 1000 reached" in r.stderr

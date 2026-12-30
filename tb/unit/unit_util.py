"""Builds and runs the cocotb tests of one block (Verilator, assertions on).

A block test is a pytest function that calls run_block() with a Block and the
name of the cocotb test module that drives it. run_block() raises
UnitTestError, with the end of the simulation log, if a cocotb test fails, if
an assertion fires, or if no test ran. Verilator warnings fail the build.

check_error_is_caught() runs the same tests on a copy of the block with one
deliberate RTL error and requires them to fail, which shows that they can.
Every block test file has at least one (each block's ERRORS list).

Every run has a seed for Python's random module, printed in the output and in
the log. It is 1 unless UNIT_SEED is set, so a normal run is reproducible and
a failure from a run with another seed can be replayed:

    UNIT_SEED=1234 python -m pytest tb/unit/<block>

With UNIT_COVERAGE=<folder> the blocks are built in that folder with line and toggle
coverage, and each run of a block leaves <folder>/<block>/coverage-<n>.dat. This is for
scripts/code_coverage.py. The tests with a deliberate error are skipped there, because only the
real RTL is measured; the normal run has them all.

A build uses at most JOBS compilers (default 2). It is made once per pytest
run and shared by the tests that use the same sources and parameters.
"""

import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import cocotb_tools.runner as cocotb_runner
import pytest

ROOT = Path(__file__).resolve().parents[2]
COVERAGE = os.environ.get("UNIT_COVERAGE", "")
BUILD = Path(COVERAGE).resolve() if COVERAGE else ROOT / "build" / "unit"
COVERAGE_ARGS = ["--coverage-line", "--coverage-toggle"] if COVERAGE else []
LOG_LINES = 40

# Reuses the compiled Verilator runtime (see the script).
os.environ["OBJCACHE"] = str(ROOT / "tb" / "unit" / "cached_compile.sh")
os.environ.setdefault("UNIT_OBJECT_CACHE", str(BUILD / "object_cache"))

# The runner would use every processor of the machine.
cocotb_runner.MAX_PARALLEL_BUILD_JOBS = int(os.environ.get("JOBS", "2"))


class UnitTestError(AssertionError):
    """A block's tests failed."""


class BuildError(AssertionError):
    """A block does not build, so its tests did not run."""


@dataclass(frozen=True)
class RtlError:
    """A deliberate error: old, which occurs once in file, becomes new."""

    name: str
    file: str  # path from the repository root
    old: str
    new: str
    # Text that the failure must contain, to show that it is the expected one.
    message: str = ""


@dataclass(frozen=True)
class Block:
    top: str
    sources: tuple[str, ...]  # paths from the repository root, packages first
    parameters: dict[str, object] = field(default_factory=dict)
    defines: tuple[str, ...] = ()
    error: RtlError | None = None
    files: dict[str, str] = field(default_factory=dict)  # name: text, for $readmemh

    def name(self) -> str:
        parts = [self.top, *(f"{k}_{v}" for k, v in sorted(self.parameters.items()))]
        parts += [*self.defines, *([f"error_{self.error.name}"] if self.error else [])]
        # Parameter values may be SystemVerilog literals such as "6'd40".
        return re.sub(r"[^\w-]", "_", "-".join(parts))


# Builds made in this pytest run: folder name -> (what was built, its runner).
_built: dict[str, tuple[Block, cocotb_runner.Runner]] = {}


def tail(log: Path) -> str:
    if not log.exists():
        return f"no log in {log}"
    lines = log.read_text(errors="replace").splitlines()[-LOG_LINES:]
    return "\n".join([f"end of {log}:", *lines])


def source_files(block: Block, build_dir: Path) -> list[Path]:
    """The block's sources; with a deliberate error, a changed copy of one."""
    files = [ROOT / s for s in block.sources]
    if block.error is None:
        return files
    e = block.error
    if e.file not in block.sources:
        raise BuildError(f"{e.name}: {e.file} is not a source of {block.top}")
    text = (ROOT / e.file).read_text()
    if text.count(e.old) != 1:
        raise BuildError(f"{e.name}: the text to change occurs {text.count(e.old)} times")
    changed = build_dir / "changed" / Path(e.file).name
    changed.parent.mkdir(parents=True, exist_ok=True)
    changed.write_text(text.replace(e.old, e.new))
    return [changed if s == e.file else f for s, f in zip(block.sources, files, strict=True)]


def build(block: Block) -> tuple[Path, cocotb_runner.Runner]:
    name = block.name()
    build_dir = BUILD / name
    if name in _built and _built[name][0] == block:
        return build_dir, _built[name][1]
    build_dir.mkdir(parents=True, exist_ok=True)
    for file, text in block.files.items():
        (build_dir / file).write_text(text)
    log = build_dir / "build.log"
    runner = cocotb_runner.get_runner("verilator")
    sources = source_files(block, build_dir)
    try:
        runner.build(
            sources=sources,
            hdl_toplevel=block.top,
            parameters=block.parameters,
            defines={d: 1 for d in block.defines},
            build_args=["--assert", "-Wall", *COVERAGE_ARGS],
            build_dir=build_dir,
            log_file=log,
            always=True,
        )
    except (Exception, SystemExit) as e:
        raise BuildError(f"{name} does not build: {e}\n{tail(log)}") from None
    _built[name] = (block, runner)
    return build_dir, runner


def run_block(block: Block, test_module: str, test_filter: str | None = None) -> int:
    """Run the tests of test_module on the block; returns how many ran."""
    seed = int(os.environ.get("UNIT_SEED", "1"), 0)
    build_dir, runner = build(block)
    log = build_dir / f"{test_module}.log"
    results = build_dir / f"{test_module}.xml"
    results.unlink(missing_ok=True)
    problem = ""
    plusargs = []
    if COVERAGE:
        number = len(list(build_dir.glob("coverage-*.dat")))
        plusargs = [f"+verilator+coverage+file+{build_dir / f'coverage-{number}.dat'}"]
    try:
        runner.test(
            hdl_toplevel=block.top,
            test_module=test_module,
            build_dir=build_dir,
            seed=seed,
            test_filter=test_filter,
            plusargs=plusargs,
            results_xml=str(results),
            log_file=log,
        )
    except (Exception, SystemExit) as e:
        problem = f"the simulation ended with {e}"
    # A simulation that stops early, for example on a failed assertion, may
    # leave no results.
    ran = failed = 0
    if results.exists():
        try:
            ran, failed = cocotb_runner.get_results(results)
        except (Exception, SystemExit) as e:
            problem = problem or f"no usable results: {e}"
    summary = f"{build_dir.name}: {test_module}, UNIT_SEED={seed}: {ran} tests ran, {failed} failed"
    print(summary)
    # Results that a test reports, for example coverage counts.
    for line in log.read_text(errors="replace").splitlines() if log.exists() else []:
        if "RESULT " in line:
            print("  " + line.split("RESULT ", 1)[1])
    if problem or failed or not ran:
        raise UnitTestError("\n".join(filter(None, [summary, problem, tail(log)])))
    return ran


def check_error_is_caught(block: Block, error: RtlError, test_module: str) -> None:
    """The tests must fail in simulation on the block with the error."""
    if COVERAGE:
        pytest.skip("coverage is measured on the real RTL only")
    changed = replace(block, error=error)
    try:
        run_block(changed, test_module)
    except UnitTestError as e:
        reasons = [
            x.strip() for x in str(e).splitlines() if "Error" in x and "%Error: Verilog" not in x
        ]
        reasons = [x for x in reasons if "$stop" not in x and "Traceback" not in x]
        print(f"  error '{error.name}' is caught: {reasons[0] if reasons else 'see the log'}")
        assert error.message in str(e), f"{error.name}: failed without '{error.message}':\n{e}"
        return
    raise AssertionError(f"{error.name}: the tests of {block.top} pass with this error")

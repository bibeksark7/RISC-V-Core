"""Builds and runs the cocotb tests of one block (Verilator, assertions on).

A block test is a pytest function that calls run_block() with the module, its
sources and the cocotb test module that drives it. run_block() raises
UnitTestError, with the end of the simulation log, if a cocotb test fails, if
an assertion fires, or if no test ran. Verilator warnings fail the build.

Every run has a seed for Python's random module, printed in the output and in
the log. It is 1 unless UNIT_SEED is set, so a normal run is reproducible and
a failure from a run with another seed can be replayed:

    UNIT_SEED=1234 python -m pytest tb/unit/<block>

A build uses at most JOBS compilers (default 2). It is made once per pytest
run and shared by the tests that use the same module and parameters.
"""

import os
import re
from pathlib import Path

import cocotb_tools.runner as cocotb_runner

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build" / "unit"
LOG_LINES = 40

# The runner would use every processor of the machine.
cocotb_runner.MAX_PARALLEL_BUILD_JOBS = int(os.environ.get("JOBS", "2"))

# Builds made in this pytest run: folder name -> (what was built, its runner).
_built: dict[str, tuple[tuple, cocotb_runner.Runner]] = {}


class UnitTestError(AssertionError):
    pass


def tail(log: Path) -> str:
    if not log.exists():
        return f"no log in {log}"
    lines = log.read_text(errors="replace").splitlines()[-LOG_LINES:]
    return "\n".join([f"end of {log}:", *lines])


def build(
    top: str, sources: list[Path], parameters: dict[str, object]
) -> tuple[Path, cocotb_runner.Runner]:
    # Parameter values may be SystemVerilog literals such as "6'd40".
    name = "-".join([top, *(f"{k}_{v}" for k, v in sorted(parameters.items()))])
    name = re.sub(r"[^\w-]", "_", name)
    build_dir = BUILD / name
    wanted = (top, tuple(sources), tuple(sorted(parameters.items())))
    if name in _built and _built[name][0] == wanted:
        return build_dir, _built[name][1]
    build_dir.mkdir(parents=True, exist_ok=True)
    log = build_dir / "build.log"
    runner = cocotb_runner.get_runner("verilator")
    try:
        runner.build(
            sources=sources,
            hdl_toplevel=top,
            parameters=parameters,
            build_args=["--assert", "-Wall"],
            build_dir=build_dir,
            log_file=log,
            always=True,
        )
    except (Exception, SystemExit) as e:
        raise UnitTestError(f"{name} does not build: {e}\n{tail(log)}") from None
    _built[name] = (wanted, runner)
    return build_dir, runner


def run_block(
    top: str,
    sources: list[Path],
    test_module: str,
    parameters: dict[str, object] | None = None,
    test_filter: str | None = None,
) -> int:
    """Run the tests of test_module on the module top; returns how many ran."""
    seed = int(os.environ.get("UNIT_SEED", "1"), 0)
    build_dir, runner = build(top, sources, parameters or {})
    log = build_dir / f"{test_module}.log"
    results = build_dir / f"{test_module}.xml"
    print(f"{build_dir.name}: {test_module}, UNIT_SEED={seed}, log in {log}")
    results.unlink(missing_ok=True)
    problem = ""
    try:
        runner.test(
            hdl_toplevel=top,
            test_module=test_module,
            build_dir=build_dir,
            seed=seed,
            test_filter=test_filter,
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
    if problem or failed or not ran:
        summary = f"{test_module}: {ran} tests ran, {failed} failed"
        raise UnitTestError("\n".join(filter(None, [summary, problem, tail(log)])))
    return ran

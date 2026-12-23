"""Tests for the unit test build itself (unit_util.run_block)."""

from pathlib import Path

import pytest
from unit_util import UnitTestError, run_block

HERE = Path(__file__).resolve().parent


def smoke(tests: str, **parameters) -> int:
    return run_block(
        "smoke_counter",
        [HERE / "smoke_counter.sv"],
        "cocotb_smoke",
        parameters=parameters,
        test_filter=tests,
    )


@pytest.mark.parametrize("parameters", [{}, {"WIDTH": 6, "LIMIT": "6'd40"}])
def test_passing_test_passes(parameters):
    assert smoke("counts_like", **parameters) == 1


def test_failed_comparison_fails():
    with pytest.raises(UnitTestError, match="1 tests ran, 1 failed") as e:
        smoke("fails_comparison")
    assert "wrong on purpose" in str(e.value)


def test_failed_assertion_fails():
    with pytest.raises(UnitTestError) as e:
        smoke("fails_assertion")
    assert "smoke_counter: enabled at LIMIT" in str(e.value)


def test_no_matching_test_fails():
    with pytest.raises(UnitTestError, match="0 tests ran"):
        smoke("no_such_test")


def test_broken_source_fails():
    with pytest.raises(UnitTestError, match="does not build"):
        run_block("no_such_module", [HERE / "smoke_counter.sv"], "cocotb_smoke")


def test_seed_reaches_the_tests(monkeypatch):
    """The same seed gives the same stimulus and another seed a different one."""
    log = HERE.parents[2] / "build" / "unit" / "smoke_counter" / "cocotb_smoke.log"
    enables = []
    for seed in ("7", "7", "8"):
        monkeypatch.setenv("UNIT_SEED", seed)
        smoke("counts_like")
        lines = [x for x in log.read_text().splitlines() if "stimulus: " in x]
        assert len(lines) == 1
        enables.append(lines[0].split()[-1])
    assert enables[0] == enables[1] != enables[2]

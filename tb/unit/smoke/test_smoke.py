"""Tests for the unit test build itself (unit_util)."""

import pytest
from unit_util import (
    BUILD,
    Block,
    BuildError,
    RtlError,
    UnitTestError,
    check_error_is_caught,
    run_block,
)

SOURCE = "tb/unit/smoke/smoke_counter.sv"


def counter(**parameters) -> Block:
    return Block("smoke_counter", (SOURCE,), parameters)


def smoke(tests: str, **parameters) -> int:
    return run_block(counter(**parameters), "cocotb_smoke", test_filter=tests)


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
    with pytest.raises(BuildError, match="does not build"):
        run_block(Block("no_such_module", (SOURCE,)), "cocotb_smoke")


def test_seed_reaches_the_tests(monkeypatch):
    """The same seed gives the same stimulus and another seed a different one."""
    log = BUILD / "smoke_counter" / "cocotb_smoke.log"
    enables = []
    for seed in ("7", "7", "8"):
        monkeypatch.setenv("UNIT_SEED", seed)
        smoke("counts_like")
        lines = [x for x in log.read_text().splitlines() if "stimulus: " in x]
        assert len(lines) == 1
        enables.append(lines[0].split()[-1])
    assert enables[0] == enables[1] != enables[2]


@pytest.mark.parametrize(
    ("old", "new", "outcome"),
    [
        ("count_q <= count_q + 1'b1", "count_q <= count_q + 1'b1 + 1'b0", "pass with this error"),
        ("count_q <= count_q + 1'b1", "count_q <= count_q + nothing", "does not build"),
        ("no such text", "", "occurs 0 times"),
    ],
)
def test_error_that_does_not_fail_the_tests(old, new, outcome):
    """An error counts as caught only if the tests run and fail: not if they
    pass, if the changed source does not build, or if nothing was changed."""
    good = Block("smoke_counter", (SOURCE,), {"WIDTH": 5})
    with pytest.raises(AssertionError, match=outcome):
        check_error_is_caught(good, RtlError("smoke", SOURCE, old, new), "cocotb_smoke_good")

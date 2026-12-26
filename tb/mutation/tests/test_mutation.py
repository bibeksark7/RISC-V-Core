"""Tests of scripts/mutation.py: a mutant that nothing finds, or that is found in another way
than listed, must not pass."""

import re
from concurrent.futures import ThreadPoolExecutor

import mutation as mu
import pytest
from mutants_more import MORE, Row
from mutation import UNIT_TESTS, Kill, Run, check_lists, evidence

KILL = Kill("a", "hazards", "mismatch", "rd_wdata: core")
ROWS = {"MUT-1": Row("title", ("a",), {"PIPE-1": ("hazards",)})}


def test_the_lists_are_complete():
    names = [m.name for m in [*mu.mutants.MUTANTS, *MORE]]
    assert check_lists(names, mu.all_kills(), mu.EQUIVALENT, mu.GAPS, mu.ROWS) == []


def test_every_block_with_a_unit_test_is_listed():
    """So that a mutant with a reason also runs the unit test of its block."""
    tested = set()
    for file in (mu.ROOT / "tb" / "unit").glob("*/test_*.py"):
        tested |= set(re.findall(r'Block\(\s*"(\w+)"', file.read_text()))
    blocks = {str(f.relative_to(mu.ROOT / "rtl")) for f in (mu.ROOT / "rtl").rglob("*.sv")}
    assert {b for b in blocks if b.rsplit("/", 1)[1].removesuffix(".sv") in tested} == set(
        UNIT_TESTS
    )


def test_unit_test_that_finds_a_mutant_is_that_of_its_block():
    files = {m.name: m.file for m in [*mu.mutants.MUTANTS, *MORE]}
    for kill in mu.all_kills():
        assert not kill.unit or kill.unit == UNIT_TESTS[files[kill.mutant]].folder


def uses_without_a_redirect(source: str) -> list[str]:
    """Lines of the fetch unit that read i_redirect_pc and are not under if (i_redirect)."""
    code = re.sub(r"//.*", "", source)
    # The blocks, up to the end with the same indentation, and then the single statements.
    code = re.sub(r"(?ms)^( *)if \(i_redirect\) begin$.*?^\1end", "", code)
    code = re.sub(r"if \(i_redirect\) [^;]*;", "", code)
    return [" ".join(x.split()) for x in code.splitlines() if "i_redirect_pc" in x]


def test_target_is_only_used_with_a_redirect():
    """The part of the reason for redirect_of_ex_wins that no run shows."""
    source = (mu.ROOT / "rtl/inorder/fetch_unit.sv").read_text()
    port = "input logic [31:0] i_redirect_pc,"
    assert uses_without_a_redirect(source) == [port]
    assert source.count("<= i_redirect_pc;") == 3
    for old, new in (
        ("if (i_redirect) target_q <=", "target_q <="),
        ("if (i_redirect) rsp_pc_q <=", "if (rsp_keep) rsp_pc_q <="),
        ("            if (i_redirect) begin", "            if (kill_q) begin"),
        ("assign o_req_addr  = pc_q;", "assign o_req_addr  = pc_q ^ i_redirect_pc;"),
    ):
        assert source.count(old) == 1
        assert len(uses_without_a_redirect(source.replace(old, new))) == 2


def test_every_phase_3_row_of_the_plan_has_mutants():
    plan = (mu.ROOT / "docs" / "verification_plan.md").read_text().splitlines()
    rows = [[c.strip() for c in x.split("|")[1:-1]] for x in plan if x.startswith("| MUT-")]
    assert {r[0] for r in rows if r[3] == "3"} == mu.ROWS.keys()
    for name, _, killers, *_ in rows:
        if name in mu.ROWS:
            for plan_row in mu.ROWS[name].tests:
                assert plan_row in killers


def test_mutant_without_test_or_reason_fails():
    wrong = "needs a test, or a reason why there is none, and not both"
    assert check_lists(["a", "b"], [KILL], {}, {}, ROWS) == [f"b: {wrong}"]
    assert check_lists(["a"], [KILL], {"a": "because"}, {}, ROWS) == [f"a: {wrong}"]
    assert check_lists(["a", "b"], [KILL], {"b": "x"}, {"b": "y"}, ROWS) == [f"b: {wrong}"]
    assert check_lists(["a", "b"], [KILL], {"b": "x"}, {}, ROWS) == []
    assert check_lists(["a", "b"], [KILL], {}, {"b": " "}, ROWS) == ["b: the reason is empty"]


def test_name_that_is_wrong_or_used_twice_fails():
    assert check_lists(["a", "a"], [KILL], {}, {}, ROWS) == ["a: listed twice"]
    assert check_lists(["a"], [KILL], {"c": "x"}, {}, ROWS) == ["c: no such mutant"]


def test_row_needs_a_test_of_each_plan_row():
    rows = {"MUT-1": Row("title", ("a",), {"PIPE-1": ("hazards",), "ISA-1": ("rv32ui-p-lb",)})}
    assert check_lists(["a"], [KILL], {}, {}, rows) == ["MUT-1: no test of ISA-1 for a"]
    rows = {"MUT-1": Row("title", (), {"PIPE-1": ("hazards",)})}
    assert check_lists(["a"], [KILL], {}, {}, rows) == ["MUT-1: no mutants or no tests"]


@pytest.mark.parametrize("status", ["pass", "fail", "timeout", "error", "assertion", "no result"])
def test_run_that_ends_in_another_way_fails(status):
    assert evidence(KILL, Run(status, "harness:   rd_wdata: core 1 spike 2"))[1]


def test_message_is_required_and_shown():
    assert evidence(KILL, Run("mismatch", "harness:   rd_wdata: core 1 spike 2")) == (
        "rd_wdata: core 1 spike 2",
        "",
    )
    assert "but without" in evidence(KILL, Run("mismatch", "harness:   pc_wdata: core 1"))[1]


@pytest.fixture(scope="module")
def elfs():
    return mu.build_programs()


def test_wrong_reason_is_found(elfs):
    """A mutant that a program finds, listed as one that none can find."""
    mutant = {m.name: m for m in mu.mutants.MUTANTS}["no_forwarding_wb_rs1"]
    mu.mutants.build_all([mutant])
    some = {name: elfs[name] for name in ("hello0", "hazards")}
    with ThreadPoolExecutor(2) as pool:
        found, _ = mu.survivors([mutant.name], {mutant.name: mutant.vtb}, some, pool)
    assert any("the reason is wrong, hazards (default)" in x for x in found)


def test_wrong_reason_is_found_by_the_unit_test():
    """No program finds fault_reported_again, so only the unit test shows that a reason for it
    would be wrong. The correct arguments pass."""
    mutants = {m.name: m for m in MORE}
    with mu.ProcessPoolExecutor(1) as pool:
        found = mu.unit_survivors([mutants["fault_reported_again"], mutants["x0_written"]], pool)
    assert found == ["fault_reported_again: the reason is wrong, unit:fetch_unit ends with 'fail'"]


def test_program_that_fails_on_the_core_is_an_error(elfs, monkeypatch, capfd):
    """It would find every mutant. Here the correct core is replaced by a mutant."""
    mutant = {m.name: m for m in mu.mutants.MUTANTS}["no_forwarding_wb_rs1"]
    mu.mutants.build_all([mutant])
    monkeypatch.setattr(mu, "build_core", lambda: None)
    monkeypatch.setattr(mu, "CORE", mutant.vtb)
    monkeypatch.setattr(mu.sys, "argv", ["mutation.py", "--only", mutant.name])
    assert mu.main() == 1
    assert (
        "BAD: hazards (default) ends with 'mismatch' on the correct core" in capfd.readouterr().out
    )


def test_unit_test_that_passes_on_a_mutant_is_an_error():
    """The unit test runs on the mutant: with a harmless change it passes."""
    harmless = mu.Mutant(
        "harmless",
        "common/muldiv.sv",
        "negate_remainder_q <= a_negative;",
        "negate_remainder_q <= a_negative && 1'b1;",
    )
    with mu.ProcessPoolExecutor(1) as pool:
        run = pool.submit(mu.run_unit_test, harmless.file, harmless).result()
    assert run.status == "pass"
    kill = Kill("harmless", "unit:muldiv", "fail", "")
    assert evidence(kill, run)[1] == "ended with 'pass', expected 'fail'"

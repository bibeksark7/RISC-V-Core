"""scripts/formal_checks.py reports every way in which a formal check can be worthless.

The first tests use a stub in place of SymbiYosys. The others run the real tools
on configurations with a mistake: a depth that is too small, a wrapper that
assumes too much, and riscv-formal's own csrc_inc check without the patch.
"""

import fcntl
import os
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import formal_checks as fc

ROOT = fc.ROOT
CONFIG = fc.FORMAL / "checks.cfg"
WRAPPER = fc.FORMAL / "wrapper.sv"


# ------------------------------------------------------------ stub SymbiYosys

REACHED = "Reached cover statement in step 9 at rvfi_testbench: {}.1-42.2 (x)"
UNREACHED = "Unreached cover statement at rvfi_testbench: {}.1-42.2 (x)"
FAILED = "Assert failed in rvfi_testbench: {}.1-42.2 (x)"


@pytest.fixture
def stub(tmp_path, monkeypatch):
    """stub(status, log): make sby write this status (None: no status file) and log.

    Returns the folder with a generated check named reg_ch0.
    """

    def make(status: str | None, log: str = "", sleep: int = 0) -> Path:
        tools = tmp_path / "bin"
        tools.mkdir()
        write = f"echo '{status} 0 1' >\"$dir/status\"" if status else ":"
        (tools / "sby").write_text(
            "#!/bin/sh\n"
            f'dir="${{2%.sby}}"; mkdir -p "$dir"; sleep {sleep}\n'
            f"{write}\n"
            f"cat <<'LOG'\n{log}\nLOG\n"
        )
        (tools / "sby").chmod(0o755)
        monkeypatch.setenv("PATH", f"{tools}:{os.environ['PATH']}")
        (tmp_path / "reg_ch0.sby").write_text(
            "mode bmc\nprep -flatten\nchformal -early\n[file defines.sv]\n"
            "`define RISCV_FORMAL_CHECK_CYCLE 9\n"
        )
        return tmp_path

    return make


def test_proof_needs_a_pass(stub):
    assert fc.run_proof("reg_ch0", stub("PASS")).ok


@pytest.mark.parametrize("status", ["FAIL", "UNKNOWN", "ERROR", None])
def test_any_other_status_is_no_proof(stub, status):
    r = fc.run_proof("reg_ch0", stub(status))
    assert not r.ok
    assert r.text == (status or "NO RESULT")


def test_timeout_is_no_proof_and_no_kill(stub, monkeypatch):
    monkeypatch.setattr(fc, "TIMEOUT_S", 1)
    folder = stub("PASS", sleep=30)
    for run in (fc.run_proof, fc.run_reach, fc.run_mutant):
        r = run("reg_ch0", folder)
        assert (r.ok, r.text) == (False, "TIMEOUT")


def test_a_result_of_an_earlier_run_does_not_count(stub):
    folder = stub(None)
    (folder / "reg_ch0.proof").mkdir()
    (folder / "reg_ch0.proof" / "status").write_text("PASS 0 1\n")
    assert fc.run_proof("reg_ch0", folder).text == "NO RESULT"


def test_mutant_must_fail_in_an_assertion(stub):
    r = fc.run_mutant("reg_ch0", stub("FAIL", FAILED.format("a.sv:42")))
    assert (r.ok, r.text) == (True, "a.sv:42")


@pytest.mark.parametrize("status", ["PASS", "FAIL", "UNKNOWN", "ERROR", None])
def test_mutant_without_a_failed_assertion_survives(stub, status):
    assert not fc.run_mutant("reg_ch0", stub(status)).ok


def test_reach_needs_every_assertion(stub):
    log = f"{REACHED.format('a.sv:42')}\n{REACHED.format('a.sv:44')}"
    r = fc.run_reach("reg_ch0", stub("PASS", log))
    assert (r.ok, r.text) == (True, "2/2")


@pytest.mark.parametrize(
    ("status", "log", "message"),
    [
        (
            "FAIL",
            f"{REACHED.format('a.sv:42')}\n{UNREACHED.format('a.sv:44')}",
            "not reached: a.sv:44",
        ),
        ("PASS", "", "no assertion found"),
        ("ERROR", REACHED.format("a.sv:42"), "ERROR"),
        ("UNKNOWN", REACHED.format("a.sv:42"), "UNKNOWN"),
    ],
)
def test_reach_reports_what_is_missing(stub, status, log, message):
    r = fc.run_reach("reg_ch0", stub(status, log))
    assert (r.ok, r.text) == (False, message)


def test_reach_rejects_an_entry_that_is_reached(stub, monkeypatch):
    monkeypatch.setitem(fc.NOT_REACHED, "reg_ch0", ["a.sv:42"])
    r = fc.run_reach("reg_ch0", stub("PASS", REACHED.format("a.sv:42")))
    assert (r.ok, r.text) == (False, "listed, but reached or gone: a.sv:42")


def test_the_generator_must_not_change_unnoticed():
    with pytest.raises(SystemExit, match="occurs 0 times"):
        fc.reach_version("reg_ch0", "mode prove\n[file defines.sv]\n")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("\nreg         1", "\n#reg 1", r"in the list, not generated: \['reg_ch0'\]"),
        ("\n001 m rw", "\n001 m rw\n002 m rw", r"not in the list: \['csr_ill_002_ch0'\]"),
    ],
)
def test_missing_and_extra_checks_fail(tmp_path, monkeypatch, capsys, old, new, message):
    text = CONFIG.read_text()
    assert text.count(old) == 1
    config = tmp_path / "checks.cfg"
    config.write_text(text.replace(old, new))
    monkeypatch.setattr(fc, "BUILD", tmp_path / "build")
    monkeypatch.setattr(sys, "argv", ["formal_checks.py", "--config", str(config)])
    assert fc.main() == 1
    assert re.search(message, capsys.readouterr().out)


def test_two_runs_at_once_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    monkeypatch.setattr(sys, "argv", ["formal_checks.py"])
    with (tmp_path / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(SystemExit, match="another run"):
            fc.main()


def test_a_check_that_fails_on_the_correct_core_has_not_found_its_mutant(
    tmp_path, monkeypatch, capsys
):
    failed = fc.Result(True, "a.sv:42")
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    monkeypatch.setattr(fc, "run_proof", lambda *_: fc.Result(False, "FAIL"))
    monkeypatch.setattr(fc, "run_reach", lambda *_: fc.Result(True, "1/1"))
    monkeypatch.setattr(fc, "run_mutant", lambda *_: failed)
    monkeypatch.setattr(sys, "argv", ["formal_checks.py", "reg_ch0"])
    assert fc.main() == 1
    out = capsys.readouterr().out
    assert "BAD(no proof)" in out
    row = next(line for line in out.splitlines() if line.startswith("reg_ch0"))
    assert row.split()[2:6] == ["BAD(FAIL)", "0", "1/1", "0"]


@pytest.mark.parametrize(
    ("result", "text", "code"),
    [
        (fc.Result(True, "PASS"), "not-found", 0),
        (fc.Result(False, "FAIL"), "BAD(FAIL)", 1),
        (fc.Result(False, "TIMEOUT"), "BAD(TIMEOUT)", 1),
    ],
)
def test_a_gap_must_still_be_one(tmp_path, monkeypatch, capsys, result, text, code):
    good = fc.Result(True, "PASS")
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    monkeypatch.setattr(fc, "GAPS", [("reg_ch0", "mcycle_write_ignored")])
    monkeypatch.setattr(
        fc, "run_proof", lambda _, d: result if "on_mcycle_write_ignored" in str(d) else good
    )
    monkeypatch.setattr(fc, "run_reach", lambda *_: fc.Result(True, "1/1"))
    monkeypatch.setattr(fc, "run_mutant", lambda *_: fc.Result(True, "a.sv:42"))
    monkeypatch.setattr(sys, "argv", ["formal_checks.py", "reg_ch0"])
    assert fc.main() == code
    row = next(r for r in capsys.readouterr().out.splitlines() if r.startswith("gap "))
    assert row.split() == ["gap", "reg_ch0", "1/12", text, "0", "mcycle_write_ignored"]


@pytest.mark.parametrize(
    ("proof", "mutant", "text"),
    [
        (fc.Result(True, "PASS"), fc.Result(True, "a.sv:42"), "a.sv:42"),
        (fc.Result(True, "PASS"), fc.Result(False, "PASS"), "BAD(PASS)"),
        (fc.Result(True, "PASS"), fc.Result(False, "TIMEOUT"), "BAD(TIMEOUT)"),
        (fc.Result(False, "FAIL"), fc.Result(True, "a.sv:42"), "BAD(no proof)"),
    ],
)
def test_a_further_mutant_must_be_found(tmp_path, monkeypatch, capsys, proof, mutant, text):
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    monkeypatch.setattr(fc, "ALSO_FINDS", [("reg_ch0", "mcycle_write_ignored")])
    monkeypatch.setattr(fc, "run_proof", lambda *_: proof)
    monkeypatch.setattr(fc, "run_reach", lambda *_: fc.Result(True, "1/1"))
    first = fc.Result(True, "a.sv:42")
    monkeypatch.setattr(
        fc, "run_mutant", lambda _, d: mutant if "on_mcycle_write_ignored" in str(d) else first
    )
    monkeypatch.setattr(sys, "argv", ["formal_checks.py", "reg_ch0"])
    assert fc.main() == (1 if "BAD" in text else 0)
    row = next(r for r in capsys.readouterr().out.splitlines() if r.startswith("also "))
    assert row.split(maxsplit=3) == [
        "also",
        "reg_ch0",
        "1/12",
        f"{text:<26} 0    mcycle_write_ignored",
    ]


def test_the_shares_together_run_every_check_and_mutant_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    monkeypatch.setattr(fc, "run_proof", lambda *_: fc.Result(True, "PASS"))
    monkeypatch.setattr(fc, "run_reach", lambda *_: fc.Result(True, "1/1"))
    monkeypatch.setattr(fc, "run_mutant", lambda *_: fc.Result(True, "a.sv:42"))
    seen, further = [], []
    for part in ("1/2", "2/2"):
        monkeypatch.setattr(sys, "argv", ["formal_checks.py", "--share", part])
        assert fc.main() == 0
        rows = [
            r.split()
            for r in capsys.readouterr().out.splitlines()
            if not r.startswith(("#", "check "))
        ]
        checks = [r[0] for r in rows if r[0] != "also"]
        assert len(checks) == len(fc.CHECKS) / 2
        seen += checks
        further += [(r[1], r[5]) for r in rows if r[0] == "also"]
    assert sorted(seen) == sorted(fc.CHECKS)
    assert sorted(further) == sorted(fc.ALSO_FINDS)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--share", "0/2"],
        ["--share", "3/2"],
        ["--share", "2"],
        ["--share", "2/2", "reg_ch0"],
        ["--share", "1/2", "--report"],
    ],
)
def test_a_wrong_share_is_refused(tmp_path, monkeypatch, arguments):
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    monkeypatch.setattr(sys, "argv", ["formal_checks.py", *arguments])
    with pytest.raises(SystemExit) as stop:
        fc.main()
    assert stop.value.code == 2


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("csr_written = 0;", "csr_written = 1;"),  # the line to change is another one
        (" \t\t\tend else begin\n", " \t\t\tend else if (1) begin\n"),  # its surroundings are
    ],
)
def test_a_patch_that_does_not_fit_ends_the_run(tmp_path, monkeypatch, old, new):
    monkeypatch.setattr(fc, "BUILD", tmp_path / "build")
    (patch,) = fc.PATCHES.glob("*.patch")
    text = patch.read_text()
    assert old in text
    (tmp_path / patch.name).write_text(text.replace(old, new))
    with pytest.raises(SystemExit, match=f"{patch.name} does not apply"):
        fc.make_base("core", CONFIG, ROOT / "rtl", patches=tmp_path)


def test_a_fault_that_riscv_formal_has_corrected_ends_the_run(tmp_path):
    """The patch is then no longer needed, and must not be skipped in silence."""
    shutil.copytree(fc.RISCV_FORMAL / "checks", tmp_path / "checks")
    fc.apply_patches(tmp_path, fc.PATCHES)
    with pytest.raises(SystemExit, match="does not apply"):
        fc.apply_patches(tmp_path, fc.PATCHES)


# -------------------------------------------------------------------- report


@pytest.fixture
def one_gap(monkeypatch):
    """A gap for the tests of reports, because the committed list may be empty."""
    monkeypatch.setattr(fc, "GAPS", [("csrw_mcycle_ch0", "mcycle_write_ignored")])


def good_report() -> tuple[str, list[str], dict[str, str]]:
    depths = dict.fromkeys(fc.CHECKS, "14")
    rows = [
        f"{c}  14  PASS  9  {'-' if c == 'cover' else '2/2'}  9  {m}  9  "
        + ("wrapper.imem_two_seen, wrapper.x" if c == "cover" else "rvfi_reg_check.sv:42")
        for c, m in fc.CHECKS.items()
    ]
    rows += [f"also {c}  14  rvfi_csrc_inc_check.sv:77  9  {m}" for c, m in fc.ALSO_FINDS]
    rows += [f"gap {c}  14  not-found  9  {m}" for c, m in fc.GAPS]
    return "\n".join(["# rtl tree: abc", "check  depth", *rows, "# end"]), ["rtl tree: abc"], depths


def test_a_good_report_is_accepted(one_gap):
    assert fc.report_errors(*good_report()) == []


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("tree: abc", "tree: abd", "not in the report: rtl tree: abc"),
        ("\nreg_ch0 ", "\n# reg_ch0 ", "no row for reg_ch0"),
        ("\nreg_ch0 ", "\nregs_ch0 ", "unexpected row: regs_ch0"),
        ("reg_ch0  14", "reg_ch0  5", "reg_ch0: depth 5, now 14"),
        (
            "reg_ch0  14  PASS",
            "reg_ch0  14  BAD(TIMEOUT)",
            "reg_ch0: proof BAD(TIMEOUT), reach 2/2",
        ),
        (
            "reg_ch0  14  PASS  9  2/2",
            "reg_ch0  14  PASS  9  BAD(x)",
            "reg_ch0: proof PASS, reach BAD(x)",
        ),
        (
            "no_forwarding_mem_rs1",
            "alu_result_bit",
            "reg_ch0: mutant alu_result_bit: rvfi_reg_check.sv:42",
        ),
        (
            "no_forwarding_mem_rs1  9  rvfi_reg_check.sv:42",
            "no_forwarding_mem_rs1  9  BAD(PASS)",
            "reg_ch0: mutant no_forwarding_mem_rs1: BAD(PASS)",
        ),
        (
            "gap csrw_mcycle_ch0  14  not-found",
            "gap csrw_mcycle_ch0  14  BAD(FAIL)",
            "gap csrw_mcycle_ch0 mcycle_write_ignored: depth 14, BAD(FAIL)",
        ),
        (
            "gap csrw_mcycle_ch0  14",
            "gap csrw_mcycle_ch0  5",
            "gap csrw_mcycle_ch0 mcycle_write_ignored: depth 5, not-found",
        ),
        (
            "also csrc_inc_mcycle_ch0  14  rvfi_csrc_inc_check.sv:77",
            "also csrc_inc_mcycle_ch0  14  BAD(PASS)",
            "also csrc_inc_mcycle_ch0 mcycle_write_ignored: depth 14, BAD(PASS)",
        ),
        (
            "also csrc_inc_mcycle_ch0  14",
            "also csrc_inc_mcycle_ch0  5",
            "also csrc_inc_mcycle_ch0 mcycle_write_ignored: depth 5, rvfi_csrc_inc_check.sv:77",
        ),
    ],
)
def test_a_bad_report_is_rejected(one_gap, old, new, message):
    report, versions, depths = good_report()
    assert report.count(old) == 1
    assert message in fc.report_errors(report.replace(old, new), versions, depths)


@pytest.mark.parametrize(
    "row",
    [
        "gap csrw_mcycle_ch0  14  not-found  9  mcycle_write_ignored\n",
        "also csrc_inc_mcycle_ch0  14  rvfi_csrc_inc_check.sv:77  9  mcycle_write_ignored\n",
    ],
)
def test_a_missing_gap_or_further_mutant_is_rejected(one_gap, row):
    report, versions, depths = good_report()
    assert report.count(row) == 1
    errors = fc.report_errors(report.replace(row, ""), versions, depths)
    assert len(errors) == 1
    assert errors[0].startswith(f"{row.split()[0]} in the report")


# ----------------------------------------------------------------- real runs


def config_with(tmp_path: Path, check: str, depth: str) -> Path:
    """checks.cfg with another depth line for one check."""
    text, count = re.subn(rf"(?m)^{check} .*$", f"{check} {depth}", CONFIG.read_text())
    assert count == 1
    config = tmp_path / "checks.cfg"
    config.write_text(text)
    return config


def test_a_shallow_register_check_passes_on_a_broken_core_but_not_the_guard(tmp_path, monkeypatch):
    """SymbiYosys alone does not notice this: its proof passes on the mutant."""
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    rtl = fc.make_mutant("no_forwarding_mem_rs1")
    shallow = fc.make_base("shallow", config_with(tmp_path, "reg", "1 5"), rtl)
    assert fc.run_proof("reg_ch0", shallow).text == "PASS"
    guard = fc.run_reach("reg_ch0", shallow)
    assert not guard.ok
    assert guard.text == "not reached: rvfi_reg_check.sv:42; not reached: rvfi_reg_check.sv:44"

    committed = fc.make_base("committed", CONFIG, rtl)
    assert fc.run_mutant("reg_ch0", committed).text == "rvfi_reg_check.sv:42"
    assert fc.run_reach("reg_ch0", committed).ok


def test_a_shallow_instruction_check_is_an_error(tmp_path, monkeypatch):
    """No instruction retires in 4 cycles, so the assumptions cannot be met."""
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    folder = fc.make_base("shallow", config_with(tmp_path, "insn", "4"), ROOT / "rtl")
    assert not fc.run_proof("insn_add_ch0", folder).ok
    assert not fc.run_reach("insn_add_ch0", folder).ok


@pytest.mark.parametrize("check", ["csrc_inc_mcycle_ch0", "csrc_inc_minstret_ch0"])
def test_only_the_patch_makes_csrc_inc_pass_on_the_correct_core(tmp_path, monkeypatch, check):
    """riscv-formal's own check forgets a write after one cycle and rejects a correct run."""
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    (tmp_path / "none").mkdir()
    original = fc.make_base("original", CONFIG, ROOT / "rtl", patches=tmp_path / "none")
    r = fc.run_proof(check, original)
    assert (r.text, fc.failed_assertion(r.log)) == ("FAIL", "rvfi_csrc_inc_check.sv:76")
    patched = fc.make_base("patched", CONFIG, ROOT / "rtl")
    assert fc.run_proof(check, patched).text == "PASS"


@pytest.mark.parametrize(
    ("assumption", "missed"),
    [
        ("imem_req_ready", "imem_stall_seen"),
        ("imem_inflight == 0 || imem_rsp_valid", "imem_late_seen"),
        ("!(imem_inflight == 1 && !imem_rsp_valid) || !imem_req_ready", "imem_two_seen"),
        ("dmem_req_ready", "dmem_stall_seen"),
        ("dmem_inflight == 0 || dmem_rsp_valid", "dmem_late_seen"),
        ("!(dmem_inflight == 1 && !dmem_rsp_valid) || !dmem_req_ready", "dmem_two_seen"),
    ],
)
def test_a_wrapper_that_assumes_too_much_fails_the_covers(
    tmp_path, monkeypatch, assumption, missed
):
    formal = tmp_path / "formal"
    formal.mkdir()
    (formal / "pma_map.sv").write_text((fc.FORMAL / "pma_map.sv").read_text())
    text, end = WRAPPER.read_text(), "\nendmodule\n"
    assert text.count(end) == 1
    extra = f"\n    always @* if (!reset) assume ({assumption});\n{end}"
    (formal / "wrapper.sv").write_text(text.replace(end, extra))
    monkeypatch.setattr(fc, "BUILD", tmp_path)
    folder = fc.make_base("wrapper", CONFIG, ROOT / "rtl", formal)
    r = fc.run_proof("cover", folder)
    assert not r.ok
    assert f"wrapper.{missed}" in fc.lines_of(r.log, "Unreached")

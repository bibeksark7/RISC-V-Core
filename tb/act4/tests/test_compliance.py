"""Tests of scripts/act4_compliance.py: what must make the compliance run fail.

A suite has to find an error of the core with its own checks, without Spike, and every reason for
which "all pass" would be worth less than it says has to end in a failure.
"""

import re
import shutil
import struct

import act4_compliance as ac
import pytest
from mutants import MUTANTS, Mutant, build
from random_programs import simulate

# One error of the core for each suite, and the test that has to find it.
KNOWN = {m.name: m for m in MUTANTS}
WRONG_CORES = {
    "I": (KNOWN["byte_store_wrong_on_lane_3"], "I-sb-00"),
    "M": (KNOWN["divide_by_zero_negated"], "M-div-00"),
    "Zicsr": (
        Mutant(
            "csr_set_toggles_bits",
            "priv/csr_file.sv",
            "o_csr_wdata = o_csr_rdata | i_csr_operand;",
            "o_csr_wdata = o_csr_rdata ^ i_csr_operand;",
        ),
        "Zicsr-csrrs-00",
    ),
    # A core whose FENCE.I does not fetch again passes this suite: its only test jumps to the new
    # code, and a jump always fetches again here. The directed program fence_i finds that error.
    "Zifencei": (
        Mutant(
            "fence_i_with_rd_is_illegal",
            "common/decoder.sv",
            "legal   = funct3 == 3'b000 || funct3 == 3'b001;",
            "legal   = funct3 == 3'b000 || (funct3 == 3'b001 && i_insn[11:7] == '0);",
        ),
        "Zifencei-fence.i-00",
    ),
    "Sm": (KNOWN["mret_does_not_set_mpie"], "Sm_xret-00"),
    "Exceptions": (KNOWN["load_fault_before_misaligned"], "Exceptions_Sm-00"),
}
SUITES = list(WRONG_CORES)


def results(out: str) -> dict[str, list[str]]:
    """The results of each test that ran, for each kind of delays."""
    found = re.findall(r"^(\S+-\d\d) +((?:[a-zA-Z-]+ +)+)\d+ +\d+ +\d+", out, re.MULTILINE)
    return {name: words.split() for name, words in found}


def bad_lines(out: str) -> list[str]:
    return [line.removeprefix("BAD: ") for line in out.splitlines() if line.startswith("BAD: ")]


def edit_list(folder, old: str, new: str):
    text = ac.LIST.read_text()
    assert text.count(old) == 1
    changed = folder / "list.txt"
    changed.write_text(text.replace(old, new))
    return changed


# ------------------------------------------------------- the checks of the suites


def test_every_suite_passes_without_spike(runner):
    status, out, _ = runner("--alone")
    assert status == 0 and not bad_lines(out)
    assert len(results(out)) == 85
    assert all(r == ["pass"] * 3 for r in results(out).values())


@pytest.mark.parametrize("suite", SUITES)
def test_suite_finds_a_wrong_core_without_spike(suite, runner):
    mutant, name = WRONG_CORES[suite]
    build(mutant)
    status, out, err = runner("--alone", "--suite", suite, "--harness", mutant.vtb)
    assert status == 1
    assert f"{suite} {name} does not pass" in bad_lines(out)
    # The test itself says so: it is not a hang or an error of the harness.
    assert results(out)[name] == ["FAIL"] * 3
    assert f'RVCP-SUMMARY: TEST FAILED - Test File "{name}.S"' in err


@pytest.mark.parametrize("suite", SUITES)
def test_changed_expected_value_fails(suite, runner, tests_copy):
    """Spike agrees with the core here, so only the comparison with Sail's value can fail."""
    name = WRONG_CORES[suite][1]
    file = tests_copy / suite / f"{name}.elf"
    elf = bytearray(file.read_bytes())
    # A value from the middle of those that are not zero.
    places = [
        at for at in ac.signature(elf) if elf[at : at + 4] not in (bytes(4), b"\xef\xbe\xad\xde")
    ]
    at = places[len(places) // 2]
    struct.pack_into("<I", elf, at, struct.unpack_from("<I", elf, at)[0] ^ 1)
    file.write_bytes(elf)
    status, out, err = runner("--suite", suite, "--tests", tests_copy)
    assert status == 1 and bad_lines(out) == [f"{suite} {name} does not pass"]
    assert results(out)[name] == ["FAIL"] * 3
    assert f'RVCP-SUMMARY: TEST FAILED - Test File "{name}.S"' in err


def test_every_expected_value_is_compared(tests_copy):
    """Changing any one value of a test makes it fail."""
    file = tests_copy / "Zifencei" / "Zifencei-fence.i-00.elf"
    elf = file.read_bytes()
    places = [at for at in ac.signature(elf) if elf[at : at + 4] != b"\xef\xbe\xad\xde"]
    assert len(places) == len(ac.expected_values(elf)) == 9
    for at in places:
        changed = bytearray(elf)
        changed[at] ^= 1
        file.write_bytes(changed)
        assert ac.run_test(ac.HARNESS, file, "default", alone=False).result == "FAIL"


def test_missing_verdict_fails(runner, tests_copy):
    """Exit code 0 is not enough: the test has to say that it passed."""
    name = "Zifencei-fence.i-00"
    file = tests_copy / "Zifencei" / f"{name}.elf"
    elf = file.read_bytes()
    assert elf.count(b"RVCP-SUMMARY: ") >= 1
    file.write_bytes(elf.replace(b"RVCP-SUMMARY: ", b"RVCP-SUMMARX: "))
    assert simulate(ac.HARNESS, file, ac.SEED, "default").result == "pass"
    status, out, _ = runner("--suite", "Zifencei", "--tests", tests_copy)
    assert status == 1 and bad_lines(out) == [f"Zifencei {name} does not pass"]
    assert results(out)[name] == ["NO-VERDICT"] * 3


def test_verdict_must_be_of_this_test():
    line = 'RVCP-SUMMARY: TEST PASSED - Test File "I-add-00.S"\n'
    assert ac.own_verdict(line, "I-add-00") == "PASSED"
    assert ac.own_verdict(line, "I-sub-00") is None
    assert ac.own_verdict(line * 2, "I-add-00") is None
    # The framework's word for a build without expected values.
    assert ac.own_verdict(line.replace("PASSED", "SIGRUN"), "I-add-00") == "SIGRUN"


# -------------------------------------------------------------- the list of tests


def test_missing_test_fails(runner, tests_copy):
    (tests_copy / "Zicsr" / "Zicsr-csrrw-00.elf").unlink()
    status, out, _ = runner("--suite", "Zicsr", "--tests", tests_copy)
    assert status == 1
    assert bad_lines(out) == ["missing: Zicsr Zicsr-csrrw-00 is in the list, but was not built"]


def test_extra_test_fails(runner, tests_copy):
    shutil.copy(tests_copy / "M" / "M-mul-00.elf", tests_copy / "M" / "M-mul-01.elf")
    status, out, _ = runner("--suite", "Zifencei", "--tests", tests_copy)
    assert status == 1
    assert bad_lines(out) == ["extra: M M-mul-01 was built, but is not in the list"]


def test_change_of_the_selection_fails(runner, tmp_path):
    """A test cannot move to the ones that the core does not need."""
    changed = edit_list(tmp_path, "\nrun Sm Sm_mcause-00\n", "\nnot-built Sm Sm_mcause-00 S\n")
    status, out, _ = runner("--suite", "Zifencei", "--list", changed)
    assert status == 1
    assert bad_lines(out) == [
        "extra: Sm Sm_mcause-00 was built, but is not in the list",
        "left out: Sm_mcause-00 needs None in the build, ('Sm', 'S') in the list",
    ]
    changed = edit_list(tmp_path, "\nnot-built Sm Sm_F-00 F\n", "\n")
    status, out, _ = runner("--suite", "Zifencei", "--list", changed)
    assert status == 1
    assert bad_lines(out) == ["left out: Sm_F-00 needs ('Sm', 'F') in the build, None in the list"]


def test_empty_tests_are_marked_exactly(runner, tmp_path):
    name = "Zifencei-fence.i-00"
    changed = edit_list(tmp_path, f"\nrun Zifencei {name}\n", f"\nempty Zifencei {name}\n")
    status, out, _ = runner("--suite", "Zifencei", "--list", changed)
    assert status == 1
    assert bad_lines(out) == [f"Zifencei {name} compares 9 values, and the list says otherwise"]
    changed = edit_list(tmp_path, "\nempty Sm Sm_shadow-00", "\nrun Sm Sm_shadow-00")
    status, out, _ = runner("--suite", "Sm", "--delays", "default", "--list", changed)
    assert status == 1
    assert bad_lines(out) == ["Sm Sm_shadow-00 compares 0 values, and the list says otherwise"]


@pytest.mark.parametrize("line", ["run I I-add-00", "skip I I-add-00", "not-built Sm Sm_X-00"])
def test_wrong_line_in_the_list_fails(line):
    with pytest.raises(SystemExit, match="wrong line, or a test listed twice"):
        ac.read_list(f"run I I-add-00\n{line}\n")


# -------------------------------------------------------------- what the tests are


def test_tests_of_another_configuration_fail(runner, tests_copy):
    built = tests_copy / "built.txt"
    built.write_text(re.sub("^key: .*", "key: 0123456789abcdef", built.read_text()))
    status, *_ = runner("--tests", tests_copy)
    assert "build them again" in status
    built.unlink()
    status, *_ = runner("--tests", tests_copy)
    assert "no tests" in status


def test_report_is_the_whole_run(runner):
    for option in (["--alone"], ["--suite", "I"], ["--delays", "slow"], ["--harness", "x"]):
        assert runner("--report", *option)[0] == 2


def test_memory_of_the_configuration_is_that_of_the_core():
    """The linker script and Sail's region give the RAM of the harness."""
    config = ac.ROOT / "tb" / "act4" / "config"
    memory = re.search(r"ORIGIN = (0x\w+), LENGTH = (\d+)M", (config / "link.ld").read_text())
    base, size = int(memory[1], 16), int(memory[2]) << 20
    assert (base, size) == (0x8000_0000, 16 << 20)
    main = (config / "sail.json").read_text().split('"MainMemory"')
    assert len(main) == 2
    region = re.findall(r'"value": "(0x[\w]+)"', main[0])[-2:]
    assert [int(v.replace("_", ""), 16) for v in region] == [base, size]

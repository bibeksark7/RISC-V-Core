"""Tests of scripts/fpga_build.py: each condition of the report can fail. Quartus is not needed."""

import copy
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import fpga_build as fb
import quartus

CORNERS = ("Slow 1200mV 85C Model", "Slow 1200mV 0C Model", "Fast 1200mV 0C Model")


def good() -> fb.Result:
    slacks = {"setup": 1.0, "hold": 0.2, "recovery": None, "removal": None, "pulse": 9.0}
    return fb.Result(
        clocks={"MAX10_CLK1_50": 20.0, "pll": 25.0},
        corners={corner: dict(slacks) for corner in CORNERS},
        ram={"Mode": "True Dual Port", "mixed ports": "OLD_DATA"},
        ram_contents_equal=True,
        pins={name: (pin, "3.3-V LVTTL") for name, pin in fb.wanted_pins().items()},
    )


def test_good_result_has_no_problem():
    assert fb.problems(good()) == []


def change(result: fb.Result, name: str) -> None:
    corner = result.corners[CORNERS[2]]
    match name:
        case "negative setup":
            result.corners[CORNERS[0]]["setup"] = -0.001
        case "negative hold in the fast corner":
            corner["hold"] = -0.05
        case "negative recovery":
            corner["recovery"] = -1.0
        case "no hold result":
            corner["hold"] = None
        case "corner missing":
            del result.corners[CORNERS[1]]
        case "other clock":
            result.clocks["pll"] = 20.0
        case "clock missing":
            del result.clocks["pll"]
        case "unconstrained path":
            result.unconstrained = 1
        case "ignored constraint":
            result.ignored_constraints = True
        case "new data":
            result.ram["mixed ports"] = "DONT_CARE"
        case "registers instead of RAM":
            del result.ram["Mode"]
        case "other contents":
            result.ram_contents_equal = False
        case "pin moved":
            result.pins["GPIO[0]"] = ("W10", "3.3-V LVTTL")
        case "pin missing":
            del result.pins["KEY[0]"]
        case "new warning":
            result.warnings["Warning (99999): something else"] = 1


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("negative setup", "Slow 1200mV 85C Model: setup slack is -0.001"),
        ("negative hold in the fast corner", "Fast 1200mV 0C Model: hold slack is -0.05"),
        ("negative recovery", "recovery slack is -1.0"),
        ("no hold result", "hold slack is None"),
        ("corner missing", "2 corners instead of 3"),
        ("other clock", "the clocks are"),
        ("clock missing", "the clocks are"),
        ("unconstrained path", "1 paths without a constraint"),
        ("ignored constraint", "the tool ignores a constraint"),
        ("new data", "during a write gives DONT_CARE"),
        ("registers instead of RAM", "the RAM is not block RAM"),
        ("other contents", "the contents of the RAM"),
        ("pin moved", "a pin is not where pins.tcl puts it"),
        ("pin missing", "a pin is not where pins.tcl puts it"),
        ("new warning", "not explained: Warning (99999)"),
    ],
)
def test_each_condition_can_fail(name, message):
    result = copy.deepcopy(good())
    change(result, name)
    found = fb.problems(result)
    assert len(found) == 1 and message in found[0], found


def test_every_port_has_a_pin():
    """The ports of the top level, bit by bit, are the names in pins.tcl."""
    text = (fb.ROOT / "rtl/soc/de10lite_top.sv").read_text()
    ports = re.findall(r"^    (?:in|out)put  ?logic +(?:\[(\d+):0\] )?(\w+),?$", text, re.MULTILINE)
    names = {f"{name}[{i}]" for high, name in ports if high for i in range(int(high) + 1)}
    names |= {name for high, name in ports if not high}
    pins = fb.wanted_pins()
    assert set(pins) == names and len(names) == 61
    assert len(set(pins.values())) == len(pins)


def test_words_of_a_memory_file():
    text = "WIDTH=8;\nDEPTH=8;\nADDRESS_RADIX=UNS;\nDATA_RADIX=BIN;\nCONTENT BEGIN\n"
    text += "\t0    :  00000101;\n\t[1..3]  :  11111111;\n\t4 : 0;\nEND;\n"
    assert fb.mif_words(text) == {0: 5, 1: 255, 2: 255, 3: 255, 4: 0}


def test_report_must_pass_and_belong_to_the_sources(tmp_path, monkeypatch, capsys):
    report = tmp_path / "report.txt"
    monkeypatch.setattr(fb, "REPORT", report)
    monkeypatch.setattr(sys, "argv", ["fpga_build", "--check"])
    lines = [*quartus.header(fb.SOURCES), "", fb.PASS]
    report.write_text("\n".join(lines) + "\n")
    assert fb.main() == 0
    report.write_text("\n".join(lines[:-1] + ["BAD: something"]) + "\n")
    assert fb.main() == 1
    lines[0] = "# rtl: " + "0" * 40
    report.write_text("\n".join(lines) + "\n")
    assert fb.main() == 1
    assert "belongs to other sources" in capsys.readouterr().out

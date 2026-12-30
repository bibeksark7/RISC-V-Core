"""Unit test of the on-chip RAM (verification plan SOC-1)."""

import random

import pytest
import unit_util
from unit_util import Block, RtlError, check_error_is_caught, run_block

RTL = "rtl/soc/soc_ram.sv"
SMALL = Block("soc_ram", (RTL,), {"RAM_BYTES": 256})
FULL = Block("soc_ram", (RTL,), {"RAM_BYTES": 131072})
FILE = Block("soc_ram", (RTL,), {"RAM_BYTES": 256, "RAM_INIT": '"contents.hex"'})
CONTENTS = [random.Random(7).getrandbits(32) for _ in range(64)]

ERRORS = [
    RtlError(
        "wrong_byte_enable",
        RTL,
        "if (i_dmem_req_wstrb[2]) ram",
        "if (i_dmem_req_wstrb[1]) ram",
        "port: ",
    ),
    RtlError(
        "response_repeated",
        RTL,
        "dmem_rsp_valid_q <= i_dmem_req_valid;",
        "dmem_rsp_valid_q <= i_dmem_req_valid || (dmem_rsp_valid_q && i_imem_req_valid);",
        "data port: response 1",
    ),
    RtlError(
        "new_word_fetched_in_the_cycle_of_the_write",
        RTL,
        "imem_rsp_data_q <= ram[imem_word];",
        "imem_rsp_data_q <= i_dmem_req_valid && i_dmem_req_we && &i_dmem_req_wstrb &&\n"
        "        imem_word == dmem_word ? i_dmem_req_wdata : ram[imem_word];",
        "fetch port: ",
    ),
    RtlError(
        "write_without_a_request",
        RTL,
        "if (i_dmem_req_valid && i_dmem_req_we) begin",
        "if (i_dmem_req_we) begin",
        "port: ",
    ),
]


@pytest.mark.parametrize("block", [SMALL, FULL], ids=lambda b: str(b.parameters["RAM_BYTES"]))
def test_soc_ram(block):
    assert run_block(block, "cocotb_soc_ram") == 2


def test_contents_of_a_file():
    folder = unit_util.BUILD / FILE.name()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "contents.hex").write_text("".join(f"{word:08x}\n" for word in CONTENTS))
    assert run_block(FILE, "cocotb_soc_ram_init") == 1


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: e.name)
def test_deliberate_error_is_caught(error):
    check_error_is_caught(SMALL, error, "cocotb_soc_ram")

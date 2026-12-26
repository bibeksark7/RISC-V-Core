"""Harness builds of the in-order core with one deliberate RTL error each.

build_mutants() copies rtl/ once per mutant, makes the change and builds the
harness from the copy, JOBS at a time (an environment variable, default 2). A
change whose text does not occur exactly once in its file is an error, so a mutant
cannot silently disappear when the RTL changes.

CAUGHT says which program must find each mutant, and how. The harness tests
(test_core.py) and the mutation report (scripts/mutation.py) both use it.
"""

import os
import shutil
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from harness_util import BUILD, HARNESS_DIR, ROOT, run


@dataclass(frozen=True)
class Mutant:
    name: str
    file: str  # path under rtl/
    old: str
    new: str
    rvfi: bool = True  # False: a build with RVFI_EN = 0

    @property
    def vtb(self) -> Path:
        return BUILD / "mutants" / self.name / "mutant" / "Vtb"


FETCH, CORE = "inorder/fetch_unit.sv", "inorder/inorder_core.sv"
CSR, PMA = "priv/csr_file.sv", "common/pma_check.sv"

MUTANTS = [
    # MUT-13, fetch side.
    Mutant(
        "discard_removed",
        FETCH,
        "assign rsp_keep   = i_rsp_valid && stale_q == '0;",
        "assign rsp_keep   = i_rsp_valid;",
    ),
    Mutant(
        "fetch_request_withdrawn",
        FETCH,
        "assign o_req_valid = !rst && executable &&",
        "assign o_req_valid = !rst && !i_redirect && executable &&",
    ),
    Mutant(
        "data_request_withdrawn",
        CORE,
        "assign o_dmem_req_valid = mem_access && !mem_requested_q &&",
        "assign o_dmem_req_valid = mem_access && !mem_requested_q && !i_imem_rsp_valid &&",
    ),
    Mutant(
        "data_request_repeated",
        CORE,
        "assign o_dmem_req_valid = mem_access && !mem_requested_q &&",
        "assign o_dmem_req_valid = mem_access &&",
    ),
    Mutant(
        "store_leaves_before_its_response",
        CORE,
        "assign wb_go    = wb_valid_q && (!(wb_q.load || wb_q.store) || i_dmem_rsp_valid);",
        "assign wb_go    = wb_valid_q && (!wb_q.load || i_dmem_rsp_valid);",
    ),
    Mutant(
        "disabled_rvfi_not_zero",
        "inorder/rvfi_port.sv",
        "            } = '0;",
        "            } = '1 >> 2046;",  # only the last of the 2047 bits is 1
        rvfi=False,
    ),
    Mutant(
        "fence_i_does_not_restart",
        CORE,
        "mem_trap || (mem_go && mem_q.cls == CLASS_FENCE_I);",
        "mem_trap;",
    ),
    Mutant(
        "divide_by_zero_negated",
        "common/muldiv.sv",
        "(a_negative != b_negative) && i_b != '0;",
        "(a_negative != b_negative);",
    ),
    Mutant(
        "load_use_counted_during_memory_stall",
        CORE,
        "assign events[0]    = id_load_use && !stall_dmem;",
        "assign events[0]    = id_load_use;",
    ),
    Mutant(
        "waiting_operand_not_kept",
        CORE,
        "if (ex_rs1_ready) ex_q.rs1_data <= ex_rs1;",
        "",
    ),
    # PIPE-1: each forwarding path removed.
    Mutant(
        "no_forwarding_mem_rs1",
        CORE,
        "if (mem_valid_q && mem_q.rd == ex_q.dec.rs1) begin",
        "if (1'b0) begin",
    ),
    Mutant(
        "no_forwarding_mem_rs2",
        CORE,
        "if (mem_valid_q && mem_q.rd == ex_q.dec.rs2) begin",
        "if (1'b0) begin",
    ),
    Mutant(
        "no_forwarding_wb_rs1",
        CORE,
        "end else if (wb_valid_q && wb_q.rd == ex_q.dec.rs1) begin",
        "end else if (1'b0) begin",
    ),
    Mutant(
        "no_forwarding_wb_rs2",
        CORE,
        "end else if (wb_valid_q && wb_q.rd == ex_q.dec.rs2) begin",
        "end else if (1'b0) begin",
    ),
    # PIPE-2: the address of a load is forwarded as if it were its data.
    Mutant(
        "load_data_not_waited_for",
        CORE,
        "assign mem_has_value = mem_q.cls != CLASS_LOAD;",
        "assign mem_has_value = 1'b1;",
    ),
    # Without the stall in ID the instruction waits in EX instead, so only the
    # counters show the difference.
    Mutant(
        "load_use_stall_removed",
        CORE,
        "assign id_load_use = id_valid &&",
        "assign id_load_use = 1'b0 && id_valid &&",
    ),
    # PIPE-3: the instruction behind a taken branch is not dropped.
    Mutant(
        "wrong_path_not_dropped",
        FETCH,
        "assign o_valid    = (rsp_keep || !bypass) && !i_redirect;",
        "assign o_valid    = (rsp_keep || !bypass);",
    ),
    # PIPE-4: the result is taken before the unit has it.
    Mutant(
        "muldiv_result_not_waited_for",
        CORE,
        "(!ex_muldiv || (md_started_q && md_valid));",
        "(!ex_muldiv || md_started_q);",
    ),
    # PIPE-5.
    Mutant(
        "csr_does_not_restart",
        CORE,
        "assign mem_redirect = mem_csr || mem_mret ||",
        "assign mem_redirect = mem_mret ||",
    ),
    # TRAP-1 to TRAP-4.
    Mutant("mtval_has_all_32_bits", CORE, "ex_d.tval  = id_insn;", "ex_d.tval  = id_word;"),
    Mutant(
        "load_fault_before_misaligned",
        CORE,
        "mem_d.cause = ex_misaligned ? CAUSE_LOAD_MISALIGNED : CAUSE_LOAD_FAULT;",
        "mem_d.cause = ex_attr[0] ? CAUSE_LOAD_MISALIGNED : CAUSE_LOAD_FAULT;",
    ),
    Mutant(
        "store_fault_before_misaligned",
        CORE,
        "mem_d.cause = ex_misaligned ? CAUSE_STORE_MISALIGNED : CAUSE_STORE_FAULT;",
        "mem_d.cause = ex_attr[1] ? CAUSE_STORE_MISALIGNED : CAUSE_STORE_FAULT;",
    ),
    Mutant(
        "trap_does_not_drop_ex",
        CORE,
        "assign ex_go       = ex_valid_q && mem_ready && !mem_redirect &&",
        "assign ex_go       = ex_valid_q && mem_ready && !(mem_redirect && !mem_trap) &&",
    ),
    Mutant(
        "dropped_multiply_keeps_running",
        CORE,
        ".i_flush (mem_redirect),",
        ".i_flush (1'b0),",
    ),
    Mutant(
        "mret_does_not_set_mpie",
        CSR,
        "mstatus_value(1'b1, state_q.mstatus[MSTATUS_MPIE]);",
        "mstatus_value(1'b0, state_q.mstatus[MSTATUS_MPIE]);",
    ),
    # CSR-1.
    Mutant(
        "extra_csr_addresses",
        CSR,
        "query_exists = i_query_addr[4:0] >= 5'd3 &&",
        "query_exists = i_query_addr[4:0] >= 5'd2 &&",
    ),
    Mutant(
        "mtvec_bit_1_writable",
        CSR,
        "MTVEC_MASK = 32'hFFFF_FFFD;",
        "MTVEC_MASK = 32'hFFFF_FFFF;",
    ),
    # CSR-2: values that co-simulation copies from the core.
    Mutant(
        "marchid_not_zero",
        CSR,
        "            CSR_MCONTEXT:  o_csr_rdata = {26'b0, mcontext_q};",
        "            CSR_MARCHID: o_csr_rdata = 32'd1;\n"
        "            CSR_MCONTEXT:  o_csr_rdata = {26'b0, mcontext_q};",
    ),
    Mutant("hpm_counters_not_reset", CSR, "hpm_q           <= '0;", ""),
    # CNT-1 to CNT-3.
    Mutant(
        "minstret_counts_traps",
        CORE,
        ".i_retire     (mem_go && !mem_q.exc),",
        ".i_retire     (mem_go),",
    ),
    Mutant(
        "mcycle_has_no_carry",
        CSR,
        "state_d.mcycle   = state_q.mcycle + 64'd1;",
        "state_d.mcycle   = {state_q.mcycle[63:32], state_q.mcycle[31:0] + 32'd1};",
    ),
    Mutant(
        "mcycleh_write_clears_mcycle",
        CSR,
        "state_d.mcycle = {o_csr_wdata, state_q.mcycle[31:0]};",
        "state_d.mcycle = {o_csr_wdata, 32'd0};",
    ),
    Mutant(
        "event_id_off_by_one",
        CSR,
        "if (i_csr_addr[11:5] == RANGE_EVENT) o_csr_rdata = i + 1;",
        "if (i_csr_addr[11:5] == RANGE_EVENT) o_csr_rdata = i;",
    ),
    Mutant(
        "hpm_high_half_not_written",
        CSR,
        "hpm_d[i] = {o_csr_wdata, hpm_q[i][31:0]};",
        "hpm_d[i] = hpm_q[i];",
    ),
    Mutant(
        "trapping_jump_counted_as_flush",
        CORE,
        "assign events[4]    = ex_redirect;",
        "assign events[4]    = ex_go && ex_taken;",
    ),
    Mutant(
        "mret_not_counted",
        CORE,
        "assign events[5]    = mem_redirect;",
        "assign events[5]    = mem_redirect && !mem_mret;",
    ),
    Mutant(
        "stall_events_swapped",
        CORE,
        ".i_hpm_event  (NUM_HPM'(events)),",
        ".i_hpm_event  (NUM_HPM'({events[5:4], events[2], events[3], events[1:0]})),",
    ),
    # The error of bug log entry 11.
    Mutant(
        "operand_wait_not_counted",
        CORE,
        "(mem_access && !mem_accepted) ||\n"
        "        (ex_valid_q && !(ex_rs1_ready && ex_rs2_ready));",
        "(mem_access && !mem_accepted);",
    ),
    # MEM-3.
    Mutant(
        "region_one_byte_too_long",
        PMA,
        "i_addr - PMA_BASE[r] < PMA_SIZE[r]",
        "i_addr - PMA_BASE[r] <= PMA_SIZE[r]",
    ),
    Mutant(
        "fetch_not_checked", FETCH, "assign executable  = attr[2];", "assign executable  = 1'b1;"
    ),
    Mutant(
        "store_not_checked",
        CORE,
        "ex_q.dec.cls == CLASS_STORE && (ex_misaligned || !ex_attr[1])",
        "ex_q.dec.cls == CLASS_STORE && ex_misaligned",
    ),
    # The RVFI port reports the right data, so only a later load of the byte shows it.
    Mutant(
        "byte_store_wrong_on_lane_3",
        "common/store_align.sv",
        "o_wdata = {4{i_data[7:0]}};",
        "o_wdata = {i_data[15:8], {3{i_data[7:0]}}};",
    ),
]


# mutant, program, exit status, message. A request error is found by the memory
# model in the same cycle, so the status is the harness's (3), and the assertion
# prints its message (spec 11.5).
CAUGHT = [
    ("discard_removed", "hello0", "assertion", "SVA-4: a stale fetch response reached decode"),
    (
        "fetch_request_withdrawn",
        "hello0",
        "error",
        "MEM-1: a waiting fetch request was changed or withdrawn",
    ),
    (
        "data_request_withdrawn",
        "rv32ui-p-sw",
        "error",
        "MEM-1: a waiting data request was changed or withdrawn",
    ),
    ("data_request_repeated", "rv32ui-p-ld_st", "error", "MEM-1: too many data requests in flight"),
    (
        "store_leaves_before_its_response",
        "rv32ui-p-sw",
        "assertion",
        "SVA-4: a data response does not belong to the instruction in WB",
    ),
    (
        "store_leaves_before_its_response",
        "fence_i",
        "assertion",
        "inorder_sva: FENCE.I did not wait for the data port",
    ),
    (
        "disabled_rvfi_not_zero",
        "hello0",
        "assertion",
        "SVA-3: an RVFI output is not 0 although the port is disabled",
    ),
    (
        "load_use_counted_during_memory_stall",
        "rv32ui-p-ld_st",
        "assertion",
        "inorder_sva: one cycle counts as two kinds of stall",
    ),
    ("fence_i_does_not_restart", "fence_i", "mismatch", "insn: core 00100513 spike 00b00513"),
    ("divide_by_zero_negated", "div_corners", "mismatch", "rd_wdata: core 00000001 spike ffffffff"),
    ("waiting_operand_not_kept", "div_corners", "mismatch", "rs1_rdata: core"),
    ("no_forwarding_mem_rs1", "hazards", "mismatch", "rs1_rdata: core"),
    ("no_forwarding_mem_rs2", "hazards", "mismatch", "rs2_rdata: core"),
    ("no_forwarding_wb_rs1", "hazards", "mismatch", "rs1_rdata: core"),
    ("no_forwarding_wb_rs2", "hazards", "mismatch", "rs2_rdata: core"),
    ("load_data_not_waited_for", "hazards", "mismatch", "rs1_rdata: core"),
    ("load_use_stall_removed", "hpm_counters", "fail", "FAIL exit code 63"),
    ("wrong_path_not_dropped", "branches", "mismatch", "pc_rdata: core"),
    ("muldiv_result_not_waited_for", "hazards", "mismatch", "rd_wdata: core"),
    ("csr_does_not_restart", "csr_restart", "mismatch", "trap: core 1 spike 0"),
    ("mtval_has_all_32_bits", "trap_causes", "mismatch", "csr.mtval.wdata (W2): core ffff0000"),
    (
        "load_fault_before_misaligned",
        "trap_causes",
        "mismatch",
        "csr.mcause.wdata (W2): core 00000005 spike 00000004",
    ),
    (
        "store_fault_before_misaligned",
        "trap_causes",
        "mismatch",
        "csr.mcause.wdata (W2): core 00000007 spike 00000006",
    ),
    ("trap_does_not_drop_ex", "trap_precision", "mismatch", "insn: core 00d42423 spike 02d68f33"),
    (
        "trap_does_not_drop_ex",
        "trap_return",
        "assertion",
        "inorder_sva: EX and MEM redirect fetch in the same cycle",
    ),
    (
        "dropped_multiply_keeps_running",
        "trap_precision",
        "assertion",
        "inorder_sva: a cycle without an instruction counts as no stall",
    ),
    ("dropped_multiply_keeps_running", "csr_restart", "mismatch", "rd_wdata: core"),
    (
        "mret_does_not_set_mpie",
        "trap_return",
        "mismatch",
        "csr.mstatus.wdata (W2): core 00001800 spike 00001880",
    ),
    ("extra_csr_addresses", "csr_sweep", "mismatch", "trap: core 0 spike 1"),
    ("mtvec_bit_1_writable", "csr_sweep", "mismatch", "csr.mtvec.rdata (R1): core ffffffff"),
    ("marchid_not_zero", "csr_reset", "fail", "FAIL exit code 28"),
    ("hpm_counters_not_reset", "csr_reset", "fail", "FAIL exit code 103"),
    ("event_id_off_by_one", "csr_reset", "fail", "FAIL exit code 303"),
    ("minstret_counts_traps", "counters", "mismatch", "csr.minstret.rdata (R2): core"),
    ("mcycle_has_no_carry", "counters", "fail", "FAIL exit code 60"),
    ("mcycleh_write_clears_mcycle", "counters", "fail", "FAIL exit code 46"),
    ("hpm_high_half_not_written", "hpm_counters", "fail", "FAIL exit code 23"),
    ("trapping_jump_counted_as_flush", "hpm_counters", "fail", "FAIL exit code 101"),
    ("mret_not_counted", "hpm_counters", "fail", "FAIL exit code 113"),
    ("stall_events_swapped", "hpm_counters", "fail", "FAIL exit code 204"),
    (
        "operand_wait_not_counted",
        "hpm_counters",
        "assertion",
        "inorder_sva: a cycle without an instruction counts as no stall",
    ),
    ("region_one_byte_too_long", "pma_bounds", "error", "dmem: cycle"),
    ("fetch_not_checked", "pma_bounds", "error", "bus error: fetch block at 0x81000000"),
    ("store_not_checked", "pma_bounds", "error", "bus error: access at 0x7ffffffc"),
    ("byte_store_wrong_on_lane_3", "rv32ui-p-sb", "mismatch", "rd_wdata: core"),
]
# The delays that show the error, if not the default ones.
DELAYS = {
    ("store_leaves_before_its_response", "rv32ui-p-sw"): "slow",
    ("store_leaves_before_its_response", "fence_i"): "slow",
    ("dropped_multiply_keeps_running", "csr_restart"): "no-delay",
    ("trap_does_not_drop_ex", "trap_return"): "no-delay",
}


def changed_sources(m: Mutant) -> dict[Path, str]:
    """Every file of rtl/, by its path under rtl/, with the mutant's change."""
    files = {f.relative_to(ROOT / "rtl"): f.read_text() for f in (ROOT / "rtl").rglob("*.sv")}
    text = files[Path(m.file)]
    assert text.count(m.old) == 1, f"{m.name}: the text to change occurs {text.count(m.old)} times"
    files[Path(m.file)] = text.replace(m.old, m.new)
    return files


def build(m: Mutant) -> None:
    folder = BUILD / "mutants" / m.name
    # The copy is only written when it differs, so an unchanged mutant is not
    # built again.
    files = changed_sources(m)
    copy = folder / "rtl"
    if not copy.exists() or files != {
        f.relative_to(copy): f.read_text() for f in copy.rglob("*.sv")
    }:
        shutil.rmtree(copy, ignore_errors=True)
        for path, text in files.items():
            (copy / path).parent.mkdir(parents=True, exist_ok=True)
            (copy / path).write_text(text)
    variant = f"mutant:inorder_core:1:1:pma:{'rvfi' if m.rvfi else 'norvfi'}"
    r = run(
        ["make", "-s", "-C", HARNESS_DIR, m.vtb, "JOBS=1", "COPT=-O0", f"BUILD={folder}"]
        + [f"RTL={folder / 'rtl'}", f"VARIANTS={variant}"]
    )
    assert r.returncode == 0, f"{m.name} does not build:\n{r.stdout[-3000:]}{r.stderr[-3000:]}"


def build_mutants(names: Iterable[str] | None = None) -> dict[str, Mutant]:
    """Build the mutants with these names, or all of them."""
    wanted = {m.name: m for m in MUTANTS}
    if names is not None:
        wanted = {name: wanted[name] for name in names}
    build_all(wanted.values())
    return wanted


def build_all(mutants: Iterable[Mutant]) -> None:
    with ThreadPoolExecutor(max_workers=int(os.environ.get("JOBS", "2"))) as pool:
        list(pool.map(build, mutants))

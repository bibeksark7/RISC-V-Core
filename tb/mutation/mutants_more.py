"""More mutants of the in-order core, besides those of tb/harness/tests/mutants.py.

The harness tests run the mutants of that file in every push. These here run only for the
mutation report (scripts/mutation.py). Each has one deliberate error, and together they
have at least one in every RTL file and in every kind of trap value.
"""

from typing import NamedTuple

from mutants import CORE, CSR, FETCH, Mutant

ALU, BRANCH, DECODER = "common/alu.sv", "common/branch_compare.sv", "common/decoder.sv"
LOAD, STORE = "common/load_align.sv", "common/store_align.sv"
MULDIV, REGFILE, RVFI = "common/muldiv.sv", "inorder/regfile.sv", "inorder/rvfi_port.sv"


def older_value(operand: str) -> Mutant:
    """MEM and WB both write the register, and the operand comes from WB."""
    return Mutant(
        f"older_value_forwarded_{operand}",
        CORE,
        f"if (mem_valid_q && mem_q.rd == ex_q.dec.{operand}) begin",
        f"if (mem_valid_q && mem_q.rd == ex_q.dec.{operand} && "
        f"!(wb_valid_q && wb_q.rd == ex_q.dec.{operand})) begin",
    )


MORE = [
    # Forwarding from the wrong stage.
    older_value("rs1"),
    older_value("rs2"),
    Mutant(
        "wb_forwards_address_of_a_load",
        CORE,
        "                ex_rs1       = wb_value;",
        "                ex_rs1       = wb_q.result;",
    ),
    Mutant(
        "load_data_forwarded_before_the_response",
        CORE,
        "assign wb_has_value  = !wb_q.load || i_dmem_rsp_valid;",
        "assign wb_has_value  = 1'b1;",
    ),
    Mutant(
        "waiting_rs2_not_kept", CORE, "            if (ex_rs2_ready) ex_q.rs2_data <= ex_rs2;\n", ""
    ),
    Mutant(
        "load_to_x0_stalls",
        CORE,
        "ex_q.dec.cls == CLASS_LOAD && ex_q.dec.rd != '0 &&",
        "ex_q.dec.cls == CLASS_LOAD &&",
    ),
    # A trap squashes everything in EX except a store.
    Mutant(
        "trap_does_not_drop_a_store",
        CORE,
        "assign ex_go       = ex_valid_q && mem_ready && !mem_redirect &&",
        "assign ex_go       = ex_valid_q && mem_ready &&\n"
        "        !(mem_redirect && !(mem_trap && ex_q.dec.cls == CLASS_STORE)) &&",
    ),
    Mutant(
        "trapping_load_writes_its_register",
        CORE,
        "            mem_d.cls = CLASS_ILLEGAL;\n            mem_d.rd  = '0;",
        "            mem_d.cls = CLASS_ILLEGAL;",
    ),
    # A wrong mtval, for one cause each.
    Mutant("mtval_0_insn_misaligned", CORE, "mem_d.tval  = ex_target;", "mem_d.tval  = ex_q.pc;"),
    Mutant(
        "mtval_1_insn_fault",
        CORE,
        "ex_d.cause = CAUSE_INSN_FAULT;\n            ex_d.tval  = id_pc;",
        "ex_d.cause = CAUSE_INSN_FAULT;",
    ),
    Mutant("mtval_2_illegal", CORE, "ex_d.tval  = id_insn;", "ex_d.tval  = {id_insn[31:7], 7'b0};"),
    Mutant(
        "mtval_3_breakpoint",
        CORE,
        "ex_d.cause = CAUSE_BREAKPOINT;\n            ex_d.tval  = id_pc;",
        "ex_d.cause = CAUSE_BREAKPOINT;",
    ),
    Mutant(
        "mtval_4_load_misaligned",
        CORE,
        "CAUSE_LOAD_MISALIGNED : CAUSE_LOAD_FAULT;\n            mem_d.tval  = alu_result;",
        "CAUSE_LOAD_MISALIGNED : CAUSE_LOAD_FAULT;\n"
        "            mem_d.tval  = ex_misaligned ? alu_result & ~32'd3 : alu_result;",
    ),
    Mutant(
        "mtval_5_load_fault",
        CORE,
        "CAUSE_LOAD_MISALIGNED : CAUSE_LOAD_FAULT;\n            mem_d.tval  = alu_result;",
        "CAUSE_LOAD_MISALIGNED : CAUSE_LOAD_FAULT;\n"
        "            mem_d.tval  = ex_misaligned ? alu_result : ex_q.pc;",
    ),
    Mutant(
        "mtval_6_store_misaligned",
        CORE,
        "CAUSE_STORE_MISALIGNED : CAUSE_STORE_FAULT;\n            mem_d.tval  = alu_result;",
        "CAUSE_STORE_MISALIGNED : CAUSE_STORE_FAULT;\n"
        "            mem_d.tval  = ex_misaligned ? alu_result & ~32'd3 : alu_result;",
    ),
    Mutant(
        "mtval_7_store_fault",
        CORE,
        "CAUSE_STORE_MISALIGNED : CAUSE_STORE_FAULT;\n            mem_d.tval  = alu_result;",
        "CAUSE_STORE_MISALIGNED : CAUSE_STORE_FAULT;\n"
        "            mem_d.tval  = ex_misaligned ? alu_result : ex_rs2;",
    ),
    Mutant(
        "mtval_11_ecall",
        CORE,
        "ex_d.cause = CAUSE_ECALL_M;",
        "ex_d.cause = CAUSE_ECALL_M;\n            ex_d.tval  = id_pc;",
    ),
    # Rest of the pipeline.
    Mutant("jalr_target_keeps_bit_0", CORE, "target_sum & ~32'd1;", "target_sum;"),
    Mutant(
        "misaligned_jump_redirects",
        CORE,
        "assign ex_redirect = ex_go && ex_taken && !ex_target[1];",
        "assign ex_redirect = ex_go && ex_taken;",
    ),
    Mutant(
        "multiply_state_survives_a_redirect",
        CORE,
        "if (rst || ex_go || mem_redirect) md_started_q <= 1'b0;",
        "if (rst || ex_go) md_started_q <= 1'b0;",
    ),
    Mutant(
        "redirect_of_ex_wins",
        CORE,
        ".i_redirect_pc(mem_redirect ? mem_target : ex_target),",
        ".i_redirect_pc(ex_redirect ? ex_target : mem_target),",
    ),
    Mutant(
        "fetch_stall_counted_during_a_multiply",
        CORE,
        "assign events[2]    = !id_valid && !stall_dmem && !stall_muldiv;",
        "assign events[2]    = !id_valid && !stall_dmem;",
    ),
    # Fetch unit.
    Mutant(
        "waiting_request_not_dropped_after_a_redirect",
        FETCH,
        "kill_q <= 1'b1;  // pc_q must stay on the bus",
        "kill_q <= 1'b0;",
    ),
    Mutant(
        "target_lost_while_a_request_waits",
        FETCH,
        "pc_q   <= kill_q ? target_q : pc_q + 32'd4;",
        "pc_q   <= kill_q && target_q == '0 ? target_q : pc_q + 32'd4;",
    ),
    Mutant(
        "late_request_not_stale",
        FETCH,
        "stale_q <= stale_q + CNT_W'(req_accept && kill_q) -",
        "stale_q <= stale_q -",
    ),
    Mutant(
        "stale_count_ignores_this_cycle",
        FETCH,
        "stale_q   <= inflight_d;",
        "stale_q   <= inflight_q;",
    ),
    Mutant("fault_reported_again", FETCH, "if (fault_push) stopped_q <= 1'b1;", ""),
    Mutant(
        "fault_before_older_instructions",
        FETCH,
        "!stopped_q && inflight_q == '0 && count_q < LIMIT;",
        "!stopped_q && count_q < LIMIT;",
    ),
    Mutant(
        "buffer_overflows",
        FETCH,
        "executable && reserved < {1'b0, LIMIT};",
        "executable && reserved - {1'b0, count_q} < {1'b0, LIMIT};",
    ),
    Mutant(
        "fetch_fault_has_an_instruction_word",
        FETCH,
        "assign new_entry.insn  = fault_push ? '0 : i_rsp_data;",
        "assign new_entry.insn  = i_rsp_data;",
    ),
    # Decoder.
    Mutant(
        "shift_by_32_is_legal",
        DECODER,
        "legal = funct7 == 7'b0000000;\n                    3'b101",
        "legal = funct7[6:1] == 6'b000000;\n                    3'b101",
    ),
    Mutant(
        "csrrs_x0_writes",
        DECODER,
        "dec.csr_write   = funct3[1:0] == 2'b01 || rs1 != 5'd0;",
        "dec.csr_write   = 1'b1;",
    ),
    Mutant(
        "fence_with_reserved_fields_is_illegal",
        DECODER,
        "legal   = funct3 == 3'b000 || funct3 == 3'b001;",
        "legal   = (funct3 == 3'b000 || funct3 == 3'b001) && rd == 5'd0 && rs1 == 5'd0;",
    ),
    Mutant(
        "jal_offset_bit_11_lost",
        DECODER,
        "i_insn[19:12], i_insn[20], i_insn[30:21], 1'b0};",
        "i_insn[19:12], i_insn[31], i_insn[30:21], 1'b0};",
    ),
    Mutant(
        "wfi_is_illegal", DECODER, "INSN_WFI:    dec.cls = CLASS_WFI;", "INSN_WFI:    legal = 1'b0;"
    ),
    # Arithmetic.
    Mutant("sra_shifts_in_zeros", ALU, "$signed(i_a) >>> i_b[4:0];", "i_a >> i_b[4:0];"),
    Mutant("slt_is_unsigned", ALU, "$signed(i_a) < $signed(i_b)}", "i_a < i_b}"),
    Mutant("bgeu_is_signed", BRANCH, "o_taken = !less_unsigned;", "o_taken = !less;"),
    Mutant(
        "mulhsu_signed_rs2",
        MULDIV,
        "assign b_signed    = i_op == MD_MULH;",
        "assign b_signed    = i_op == MD_MULH || i_op == MD_MULHSU;",
    ),
    Mutant(
        "remainder_has_sign_of_quotient",
        MULDIV,
        "negate_remainder_q <= a_negative;",
        "negate_remainder_q <= a_negative != b_negative;",
    ),
    Mutant(
        "divide_starts_behind_a_multiply",
        MULDIV,
        "assign div_ready  = !div_busy_q && mul_valid_q == '0;",
        "assign div_ready  = !div_busy_q;",
    ),
    Mutant(
        "flushed_operation_accepted",
        MULDIV,
        "assign accept  = i_valid && o_ready && !i_flush;",
        "assign accept  = i_valid && o_ready;",
    ),
    # Memory data.
    Mutant("lhu_extends_the_sign", LOAD, "data_half[15] && !i_unsigned", "data_half[15]"),
    Mutant("half_store_writes_the_low_half", STORE, "4'b0011 << i_offset;", "4'b0011;"),
    # Register file.
    Mutant(
        "read_misses_the_write_of_its_cycle",
        REGFILE,
        "else if (i_we && i_rd_addr == i_rs2_addr) o_rs2_data = i_rd_data;",
        "",
    ),
    Mutant(
        "x0_written",
        REGFILE,
        "else if (i_we && i_rd_addr != 5'd0) regs_q",
        "else if (i_we) regs_q",
    ),
    # CSRs and traps.
    Mutant("csrrc_clears_nothing", CSR, "o_csr_rdata & ~i_csr_operand;", "o_csr_rdata;"),
    Mutant(
        "trap_keeps_mie",
        CSR,
        "mstatus_value(state_q.mstatus[MSTATUS_MIE], 1'b0);",
        "mstatus_value(state_q.mstatus[MSTATUS_MIE], state_q.mstatus[MSTATUS_MIE]);",
    ),
    Mutant("mepc_bit_1_writable", CSR, "MEPC_MASK = 32'hFFFF_FFFC;", "MEPC_MASK = 32'hFFFF_FFFE;"),
    Mutant(
        "mie_has_every_bit",
        CSR,
        "o_csr_wdata & MIE_MASK;",
        "o_csr_wdata | (o_csr_wdata & MIE_MASK);",
    ),
    Mutant(
        "written_minstret_still_counts",
        CSR,
        "state_d.minstret = {state_q.minstret[63:32], o_csr_wdata};",
        "state_d.minstret = {state_q.minstret[63:32], o_csr_wdata} + 64'(i_retire);",
    ),
    Mutant(
        "mcontext_has_5_bits",
        CSR,
        "mcontext_d = o_csr_wdata[5:0];",
        "mcontext_d = {1'b0, o_csr_wdata[4:0]};",
    ),
    # The port that the lockstep comparison reads.
    Mutant(
        "rvfi_order_counts_every_cycle",
        RVFI,
        "else if (i_retire) order_q <= order_q + 64'd1;",
        "else order_q <= order_q + 64'd1;",
    ),
]

# mutant, test, how it ends, message, memory delays. A test "unit:<folder>" is the unit test of
# the block in tb/unit; it has no memory delays.
CSR_W2 = "csr.mtval.wdata (W2): core"
STALE = "SVA-4: a stale fetch response reached decode"
TWO_STALLS = "inorder_sva: one cycle counts as two kinds of stall"
MORE_CAUGHT = [
    ("older_value_forwarded_rs1", "hazards", "mismatch", "rd_wdata: core"),
    ("older_value_forwarded_rs1", "rv32ui-p-lb", "mismatch", "rd_wdata: core"),
    ("older_value_forwarded_rs2", "hazards", "mismatch", "pc_wdata: core"),
    ("older_value_forwarded_rs2", "rv32ui-p-lh", "mismatch", "pc_wdata: core"),
    ("wb_forwards_address_of_a_load", "hazards", "mismatch", "rd_wdata: core"),
    ("wb_forwards_address_of_a_load", "rv32ui-p-lb", "mismatch", "pc_wdata: core"),
    ("load_data_forwarded_before_the_response", "hazards", "mismatch", "rd_wdata: core"),
    ("load_data_forwarded_before_the_response", "rv32ui-p-lw", "mismatch", "rd_wdata: core"),
    ("waiting_rs2_not_kept", "hazards", "mismatch", "rs2_rdata: core"),
    ("load_to_x0_stalls", "hpm_counters", "fail", "FAIL exit code 236"),
    ("trap_does_not_drop_a_store", "trap_precision", "mismatch", "pc_rdata: core"),
    ("trapping_load_writes_its_register", "trap_precision", "mismatch", "rd_addr: core"),
    *((m.name, "trap_causes", "mismatch", CSR_W2) for m in MORE if m.name.startswith("mtval_")),
    ("jalr_target_keeps_bit_0", "trap_causes", "mismatch", CSR_W2),
    ("misaligned_jump_redirects", "trap_causes", "assertion", "the redirect target is not"),
    ("multiply_state_survives_a_redirect", "trap_precision", "timeout", "TIMEOUT cycle limit"),
    ("fetch_stall_counted_during_a_multiply", "hpm_counters", "assertion", TWO_STALLS),
    ("waiting_request_not_dropped_after_a_redirect", "branches", "assertion", STALE),
    ("target_lost_while_a_request_waits", "branches", "mismatch", "insn: core"),
    ("late_request_not_stale", "branches", "assertion", STALE),
    ("stale_count_ignores_this_cycle", "branches", "assertion", STALE),
    ("fault_reported_again", "unit:fetch_unit", "fail", "after a fault"),
    ("fault_before_older_instructions", "pma_bounds", "mismatch", "pc_rdata: core"),
    ("buffer_overflows", "hazards", "mismatch", "pc_rdata: core"),
    ("fetch_fault_has_an_instruction_word", "unit:fetch_unit", "fail", "fault 1, expected"),
    ("shift_by_32_is_legal", "trap_causes", "mismatch", "pc_wdata: core"),
    ("csrrs_x0_writes", "csr_sweep", "mismatch", "csr.mepc.wmask (W3): core"),
    ("fence_with_reserved_fields_is_illegal", "random-trap", "mismatch", "pc_wdata: core"),
    ("jal_offset_bit_11_lost", "trap_precision", "mismatch", "pc_wdata: core"),
    ("wfi_is_illegal", "hpm_counters", "mismatch", "pc_wdata: core"),
    ("sra_shifts_in_zeros", "rv32ui-p-sra", "mismatch", "rd_wdata: core"),
    ("slt_is_unsigned", "rv32ui-p-slt", "mismatch", "rd_wdata: core"),
    ("bgeu_is_signed", "rv32ui-p-bgeu", "mismatch", "pc_wdata: core"),
    ("mulhsu_signed_rs2", "rv32um-p-mulhsu", "mismatch", "rd_wdata: core"),
    ("remainder_has_sign_of_quotient", "div_corners", "mismatch", "rd_wdata: core"),
    ("divide_starts_behind_a_multiply", "unit:muldiv", "fail", "a result changed"),
    ("lhu_extends_the_sign", "rv32ui-p-lhu", "mismatch", "rd_wdata: core"),
    ("half_store_writes_the_low_half", "rv32ui-p-sh", "error", "do not match size 1"),
    ("read_misses_the_write_of_its_cycle", "hazards", "mismatch", "rd_wdata: core"),
    ("csrrc_clears_nothing", "csr_sweep", "mismatch", "csr.mstatus.wdata (W1): core"),
    ("trap_keeps_mie", "trap_return", "mismatch", "csr.mstatus.wdata (W2): core"),
    ("mepc_bit_1_writable", "csr_sweep", "mismatch", "rd_wdata: core fffffffe spike fffffffc"),
    ("mie_has_every_bit", "csr_sweep", "mismatch", "rd_wdata: core ffffffff spike 00000888"),
    ("written_minstret_still_counts", "counters", "mismatch", "rd_wdata: core"),
    ("mcontext_has_5_bits", "csr_sweep", "mismatch", "rd_wdata: core 0000001f spike 0000003f"),
    ("rvfi_order_counts_every_cycle", "hazards", "error", "rvfi_order does not increase by one"),
]
MORE_CAUGHT = [c if len(c) == 5 else (*c, "default") for c in MORE_CAUGHT]

# Why no program can tell the mutant from the core.
EQUIVALENT = {
    "redirect_of_ex_wins": (
        "With one redirect the fetch unit gets the same target as in the core. It gets another one "
        "in a cycle with both redirects, or with none. Both: there is no such cycle, because "
        "ex_redirect needs ex_go, and ex_go needs !mem_redirect. An assertion in "
        "tb/sva/inorder_sva.sv checks this in every run. None: fetch_unit.sv reads i_redirect_pc "
        "in three places, as the next value of pc_q, target_q and rsp_pc_q, and each of them is "
        "under 'if (i_redirect)'. No output depends on it in any other way, so its value does not "
        "matter without a redirect. A test in tb/mutation/tests checks these places in the source."
    ),
    "flushed_operation_accepted": (
        "The mutant differs only when an operation arrives in the cycle of a flush. The flush has "
        "priority in both valid registers (mul_valid_q, div_busy_q), so neither is set. The "
        "operation only changes data registers, and these are not read while their valid bit is 0: "
        "the next operation writes them again before it sets the bit. An operation that is still "
        "running cannot be overwritten either, because the flush ends it."
    ),
    "x0_written": (
        "regs_q has the entries 1 to 31. A write to entry 0 is outside its range and changes "
        "nothing, and a read of x0 gives 0 before the array is read."
    ),
}

# Why the missing test is accepted.
GAPS: dict[str, str] = {}


class Row(NamedTuple):
    """A row of verification plan section 3.11: each mutant must be found by a test of each
    plan row in tests."""

    title: str
    mutants: tuple[str, ...]
    tests: dict[str, tuple[str, ...]]


FORWARDING = (
    "older_value_forwarded_rs1",
    "older_value_forwarded_rs2",
    "wb_forwards_address_of_a_load",
    "load_data_forwarded_before_the_response",
)
ROWS = {
    "MUT-1": Row(
        "forwarding from the wrong stage",
        FORWARDING,
        {"PIPE-1": ("hazards",), "ISA-1": ("rv32ui-p-lb", "rv32ui-p-lh", "rv32ui-p-lw")},
    ),
    "MUT-2": Row(
        "load-use stall removed", ("load_use_stall_removed",), {"CNT-3": ("hpm_counters",)}
    ),
    "MUT-3": Row(
        "trap does not squash a younger store",
        ("trap_does_not_drop_a_store",),
        {"TRAP-3": ("trap_precision",)},
    ),
    "MUT-4": Row(
        "minstret counts trapping instructions",
        ("minstret_counts_traps",),
        {"CNT-1": ("counters",)},
    ),
    "MUT-5": Row(
        "wrong mtval for one cause, one mutant for each cause",
        tuple(m.name for m in MORE if m.name.startswith("mtval_")),
        {"TRAP-1": ("trap_causes",)},
    ),
}

"""What scripts/formal_checks.py expects of the riscv-formal checks (spec section 12.1).

CHECKS       every check that checks.cfg generates, with the mutant that it must find.
             Each consistency check has a mutant aimed at it; the instruction and CSR
             checks share some.
GAPS         errors that no check finds, each with the checks that come closest to it.
NOT_REACHED  assertions of riscv-formal that cannot be reached on this core, with
             the reason. The list is exact: one that is reached is an error too.
CUTS         values of the core that are free in the proof of a check, because the
             check does not depend on them.
SLOW_PATH_BY the cycle by which the slow memory paths must be over in the depth
             guard: the check cycle, or for some checks an earlier one.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Mutant:
    file: str  # path under rtl/
    old: str
    new: str


FETCH, CORE = "inorder/fetch_unit.sv", "inorder/inorder_core.sv"
CSR, PORT = "priv/csr_file.sv", "inorder/rvfi_port.sv"
ORDER = "assign o_rvfi_order     = order_q;"

MUTANTS = {
    # The consistency checks, one each.
    "no_forwarding_mem_rs1": Mutant(
        CORE, "if (mem_valid_q && mem_q.rd == ex_q.dec.rs1) begin", "if (1'b0) begin"
    ),
    "branch_does_not_redirect": Mutant(
        CORE,
        "assign ex_redirect = ex_go && ex_taken && !ex_target[1];",
        "assign ex_redirect = ex_go && ex_taken && !ex_target[1] && ex_q.dec.cls != CLASS_BRANCH;",
    ),
    # The core retires in order, so the next three checks can only fail when the port
    # reports a wrong order: neighbours swapped, or a register write or a store
    # numbered before the instruction that read the old value.
    "order_of_neighbours_swapped": Mutant(PORT, ORDER, ORDER.replace("order_q", "order_q ^ 64'd1")),
    "register_write_ordered_early": Mutant(
        PORT, ORDER, ORDER.replace("order_q", "order_q - (o_rvfi_rd_addr != '0 ? 64'd2 : 64'd0)")
    ),
    "store_ordered_early": Mutant(
        PORT, ORDER, ORDER.replace("order_q", "order_q - (o_rvfi_mem_wmask != '0 ? 64'd2 : 64'd0)")
    ),
    "trap_keeps_the_order_number": Mutant(
        PORT, "else if (i_retire) order_q", "else if (i_retire && !trap_q) order_q"
    ),
    "zero_word_is_legal": Mutant(
        CORE,
        "end else if (id_dec.cls == CLASS_ILLEGAL ||",
        "end else if ((id_dec.cls == CLASS_ILLEGAL && id_word != '0) ||",
    ),
    "data_request_only_once": Mutant(
        CORE, "if (rst || mem_go) mem_requested_q <= 1'b0;", "if (rst) mem_requested_q <= 1'b0;"
    ),
    "fetch_stays_stopped": Mutant(
        FETCH,
        "stale_q   <= inflight_d;\n                stopped_q <= 1'b0;",
        "stale_q   <= inflight_d;",
    ),
    "one_fetch_at_a_time": Mutant(
        FETCH,
        "assign o_req_valid = !rst && executable &&",
        "assign o_req_valid = !rst && inflight_q == '0 && executable &&",
    ),
    # Instructions.
    "alu_result_bit": Mutant(
        CORE,
        "default:      mem_d.result = alu_result;",
        "default:      mem_d.result = alu_result ^ 32'd1;",
    ),
    "branch_inverted": Mutant(CORE, "CLASS_BRANCH && branch_true", "CLASS_BRANCH && !branch_true"),
    "muldiv_result_bit": Mutant(
        CORE,
        "CLASS_MULDIV: mem_d.result = md_result;",
        "CLASS_MULDIV: mem_d.result = md_result ^ 32'd1;",
    ),
    # CSRs.
    "csr_operand_bit": Mutant(
        CORE, ".i_csr_operand(mem_q.result),", ".i_csr_operand(mem_q.result ^ 32'd1),"
    ),
    "every_csr_access_legal": Mutant(
        CSR,
        "assign o_query_legal = query_exists && !(i_query_write && i_query_addr[11:10] == 2'b11);",
        "assign o_query_legal = 1'b1;",
    ),
    "mcycle_counts_down": Mutant(CSR, "state_q.mcycle + 64'd1", "state_q.mcycle - 64'd1"),
    "minstret_counts_down": Mutant(
        CSR, "state_q.minstret + 64'(i_retire)", "state_q.minstret - 64'(i_retire)"
    ),
    # The counter keeps counting and the write is lost.
    "mcycle_write_ignored": Mutant(
        CSR, "state_d.mcycle = {state_q.mcycle[63:32], o_csr_wdata};", ";"
    ),
    "minstret_write_ignored": Mutant(
        CSR, "state_d.minstret = {state_q.minstret[63:32], o_csr_wdata};", ";"
    ),
    # The upcnt checks assume a small counter, so counting down from 0 is not an error to them.
    "mcycle_stands_still": Mutant(CSR, "state_q.mcycle + 64'd1", "state_q.mcycle"),
    "minstret_stands_still": Mutant(CSR, "state_q.minstret + 64'(i_retire)", "state_q.minstret"),
    "misa_has_the_a_bit": Mutant(CSR, "MISA = 32'h4000_1100", "MISA = 32'h4000_1101"),
    "mstatus_reserved_bit_set": Mutant(
        CSR, "MSTATUS_MPP = 32'h0000_1800", "MSTATUS_MPP = 32'h0000_1810"
    ),
    "mscratch_loses_a_bit": Mutant(
        CSR,
        "CSR_MSCRATCH:  state_d.mscratch = o_csr_wdata;",
        "CSR_MSCRATCH:  state_d.mscratch = o_csr_wdata & ~32'd1;",
    ),
}

ALU_IMM = "addi slti sltiu xori ori andi slli srli srai".split()
ALU_REG = "add sub sll slt sltu xor srl sra or and".split()
UPPER = "lui auipc".split()
LOADS = "lb lh lw lbu lhu".split()
STORES = "sb sh sw".split()
BRANCHES = "beq bne blt bge bltu bgeu".split()
MULDIV = "mul mulh mulhsu mulhu div divu rem remu".split()

CHECKS = {
    "cover": "one_fetch_at_a_time",
    "reg_ch0": "no_forwarding_mem_rs1",
    "pc_fwd_ch0": "branch_does_not_redirect",
    "pc_bwd_ch0": "order_of_neighbours_swapped",
    "unique_ch0": "trap_keeps_the_order_number",
    "causal_ch0": "register_write_ordered_early",
    "causal_mem_ch0": "store_ordered_early",
    "ill_ch0": "zero_word_is_legal",
    "liveness_ch0": "data_request_only_once",
    "hang": "fetch_stays_stopped",
}
for _i in [*UPPER, "jal", "jalr", *ALU_IMM, *ALU_REG, *LOADS, *STORES]:
    CHECKS[f"insn_{_i}_ch0"] = "alu_result_bit"
CHECKS |= {f"insn_{i}_ch0": "branch_inverted" for i in BRANCHES}
CHECKS |= {f"insn_{i}_ch0": "muldiv_result_bit" for i in MULDIV}
CHECKS |= {
    f"csrw_{c}_ch0": "csr_operand_bit"
    for c in "mstatus misa mie mtvec mscratch mepc mcause mtval mip mcycle minstret".split()
}
CHECKS |= {
    "csrc_const_misa_ch0": "misa_has_the_a_bit",
    "csrc_zero_mstatus_ch0": "mstatus_reserved_bit_set",
    "csrc_any_mscratch_ch0": "mscratch_loses_a_bit",
    "csrc_inc_mcycle_ch0": "mcycle_counts_down",
    "csrc_upcnt_mcycle_ch0": "mcycle_stands_still",
    "csrc_inc_minstret_ch0": "minstret_counts_down",
    "csrc_upcnt_minstret_ch0": "minstret_stands_still",
}

# One address of each block that has no CSR on this core, and the read-only
# identification CSRs, for which only a write is illegal.
UNIMPLEMENTED = "001 100 200 302 3a0 3b0 5c0 7b0 7c0 800 b01 c00 c80 fc0".split()
READ_ONLY = "f11 f12 f13 f14 f15".split()
CHECKS |= {f"csr_ill_{a}_ch0": "every_csr_access_legal" for a in [*UNIMPLEMENTED, *READ_ONLY]}


# A write to a counter is lost and the counter keeps counting. No check of riscv-formal
# compares a counter with the value that was written: csrw looks at the value that the
# port reports for the instruction, csrc_inc also accepts a value that is not below the
# earlier read, and csrc_upcnt assumes that there is no write. Simulation covers it (CNT-1,
# CNT-2).
GAPS = [
    (f"{check}_{counter}_ch0", f"{counter}_write_ignored")
    for counter in ("mcycle", "minstret")
    for check in ("csrw", "csrc_inc", "csrc_upcnt")
]


def _insn(names: list[str], *lines: int) -> dict[str, list[str]]:
    return {f"insn_{n}_ch0": [f"rvfi_insn_check.sv:{line}" for line in lines] for n in names}


def _merge(*parts: dict[str, list[str]]) -> dict[str, list[str]]:
    merged: dict[str, list[str]] = {}
    for part in parts:
        for name, places in part.items():
            merged.setdefault(name, []).extend(places)
    return merged


NO_MEMORY = [*UPPER, "jal", "jalr", *ALU_IMM, *ALU_REG, *BRANCHES, *MULDIV]
NOT_REACHED = _merge(
    # The instruction must trap, because it was fetched from outside RAM or its data
    # access is not allowed. Such a fetch retires as the word 0 with a trap and is
    # never seen as this instruction, so only loads and stores get here.
    _insn(NO_MEMORY, 144, 145, 146, 147),
    # Address, write mask and read mask of a memory access.
    _insn(NO_MEMORY, 181, 186, 187, 193),
    _insn(LOADS, 186, 187),
    _insn(STORES, 193),
    # The core reports a byte as written that the instruction does not write.
    _insn([*NO_MEMORY, *LOADS, *STORES], 189, 190),
    # rs1 is x0: the address is then below 2048 or above 0xFFFF_F7FF, never in RAM.
    _insn([*LOADS, *STORES], 164),
    # The instruction has no rs1, or no rs2.
    _insn([*UPPER, "jal"], 171),
    _insn([*UPPER, "jal", "jalr", *ALU_IMM, *LOADS], 174),
    # A CSR instruction that must trap: never fetched from outside RAM (as above), and
    # every CSR on the port may be read and written in machine mode.
    {
        name: [f"rvfi_csrw_check.sv:{line}" for line in (148, 149, 150)]
        for name in CHECKS
        if name.startswith("csrw_")
    },
    # Needs the next instruction to retire before this one. The core retires in order,
    # so the check only guards the order numbers; its mutant shows that it does.
    {"pc_bwd_ch0": ["rvfi_pc_bwd_check.sv:41"]},
)

# A net listed here loses its driver in the proof and the mutant run and takes any
# value in any cycle. The core can then do everything that the real one does and
# more, so a proof still holds for the real core, and the solver has less to look
# through. A cut that a check does depend on makes it fail; it cannot make it pass.
# The depth guard has no cuts: it must show what the real core reaches.
_CSR_READ = ["csr_rdata", "id_csr_legal"]
_RESULTS = ["alu_result", "branch_true", "load_value", "md_result"]
# mepc and trap_target stay for the instruction checks: their low bits are always 0,
# and without that the PC could be misaligned.
_DATA = [*_CSR_READ, *_RESULTS, "mepc", "trap_target"]


def _cuts(names: list[str], *kept: str) -> dict[str, list[str]]:
    nets = [*_CSR_READ, *(r for r in _RESULTS if r not in kept)]
    return {f"insn_{n}_ch0": nets for n in names}


CUTS = {
    **{f"{c}_ch0": _DATA for c in ("reg", "pc_fwd", "pc_bwd", "unique", "causal")},
    **_cuts([*UPPER, "jal", "jalr", *ALU_IMM, *ALU_REG, *STORES], "alu_result"),
    **_cuts(LOADS, "alu_result", "load_value"),
    **_cuts(BRANCHES, "branch_true"),
    **_cuts(MULDIV, "md_result"),
    **{c: _RESULTS for c in CHECKS if c.startswith("csr")},
}

SLOW_PATH_BY = {"liveness_*": "trig", "unique_*": "trig", "hang": "reset"}

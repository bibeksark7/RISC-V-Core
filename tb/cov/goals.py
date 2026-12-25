"""The coverage goals of the in-order core (verification plan, section 4).

Every bin of the coverage build must be in one of the two sets below, so a bin that
disappears from the SystemVerilog, or is added without a goal, is an error. Every bin must
be hit by the random programs, except those in EXCLUDED, which must never be hit.
"""

from collections.abc import Iterable
from itertools import product

from trace_count import BINS as RVFI_BINS
from trace_count import CAUSE, CSR, READ_ONLY


def names(prefix: str, *axes: Iterable[str]) -> set[str]:
    return {".".join((prefix, *parts)) for parts in product(*axes)}


SOURCES = ("mem", "mem_not_wb", "wb_result", "wb_load")

# Bins inside the core (tb/cov/inorder_cov.sv), which the trace does not show.
INORDER_BINS = (
    names("forward.rs1", SOURCES, ("alu", "muldiv", "branch", "jalr", "load", "store", "csr"))
    | names("forward.rs2", SOURCES, ("alu", "muldiv", "branch", "store"))
    | names("kept", ("operand1.kept", "operand2.kept"))
    | names("wait", ("load_use", "mul_busy", "div_busy"), ("rs1", "rs2", "both"))
    | names("trap_stage.in_wb", CAUSE.values(), ("empty", "load", "store", "other"))
    | names("trap_stage", ("older_in_ex_at_id", "older_in_mem_at_id", "older_in_wb_at_id"), ["yes"])
    | names("trap_stage", ("older_in_mem_at_ex", "older_in_wb_at_ex"), ["yes"])
    | names("trap_stage", ("waits_for_load", "waits_for_store", "drops_running_muldiv"), ["yes"])
    | names(
        "trap_stage.drops",
        ("alu", "branch", "jal", "jalr", "load", "store", "muldiv", "csr", "trap"),
    )
    | names("port", ("imem_accepted", "imem_stalled"), ("with_0", "with_1"))
    | names("port", ("dmem_accepted", "dmem_stalled"), ("with_0", "with_1"))
    | names("port", ("imem_in_flight", "dmem_in_flight"), ("none", "one", "two"))
    | names("discard.outstanding", ("none", "one", "two"))
    | names("discard", ("late_fetch", "late_load"), ("one", "two"))
    | {"discard.redirect_while_request_waits.yes", "carry.mcycle.carry", "carry.minstret.carry"}
)

# Bins that this core cannot hit, with the reason.
EXCLUDED = {
    name: "a CSRRW always writes, and a write to a read-only CSR raises an illegal instruction"
    for name in names("csr.access", ("csrrw", "csrrwi"), READ_ONLY.values())
} | {
    name: "this core never drops a load after its request (assertion SVA-4)"
    for name in names("discard.late_load", ("one", "two"))
}

assert CSR and not RVFI_BINS & INORDER_BINS and EXCLUDED.keys() <= RVFI_BINS | INORDER_BINS

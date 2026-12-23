"""Harness builds of the in-order core with one deliberate RTL error each.

build_mutants() copies rtl/ once per mutant, makes the change and builds the
harness from the copy, two at a time. A change whose text does not occur
exactly once in its file is an error, so a mutant cannot silently disappear when
the RTL changes.
"""

import shutil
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
]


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
        ["make", "-s", "-C", HARNESS_DIR, m.vtb, "JOBS=1", f"BUILD={folder}"]
        + [f"RTL={folder / 'rtl'}", f"VARIANTS={variant}"]
    )
    assert r.returncode == 0, f"{m.name} does not build:\n{r.stdout[-3000:]}{r.stderr[-3000:]}"


def build_mutants() -> dict[str, Mutant]:
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(build, MUTANTS))
    return {m.name: m for m in MUTANTS}

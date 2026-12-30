# Design and process decisions

Each entry records the decision, the alternatives considered, and the engineering reason.
Entries are numbered in the order they were made and are never renumbered.

---

## D-001: Compliance suite runs through the ACT4 framework with Sail 0.16

**Decision.** Architectural compliance uses riscv-arch-test on its current `act4` line, driven by
the ACT4 framework, with the Sail RISC-V model 0.16 computing the expected results. The tests
are built as self-checking ELF files and run on the core with the project's own harness.

**Alternatives.**
- *riscv-arch-test 3.10.0 with RISCOF 1.25.3.* This is the older flow. Upstream marks RISCOF as
  deprecated, and the 3.x tests live on a maintenance branch. RISCOF 1.25.3 installs on Python
  3.14 but pins GitPython 3.1.17 (a yanked release) and PyYAML 5.2, and it was never shown to
  run tests on 3.14. It would also need an older Sail build that its Sail plugin supports.
- *ACT4 at release tag 4.1.0.* A tagged release, but it targets Sail 0.13.1, three Sail
  releases behind.

**Reason.** ACT4 is the maintained, official flow, and it selects tests from a configuration
file that describes exactly what the core implements (RV32IM, Zicsr, Zifencei, machine mode,
misaligned-access behavior). Because ACT4 produces self-checking ELFs, the same test binaries
run unchanged on the in-order core, the out-of-order core, and Spike, which fits the rule that
every test runs on every core version. The cost is extra tooling (Ruby, Bundler and the
riscv-unified-db gems, plus ACT4's Python packages). That tooling only generates test binaries,
so it is installed in its own environment outside the project's Python requirements.

---

## D-002: Exact Python pins, split into CI and developer files

**Decision.** `requirements.txt` pins every package CI installs, including indirect
dependencies, to an exact version. `requirements-dev.txt` includes it and adds
developer-only packages.

**Alternatives.** Top-level pins only; a lock tool such as uv or pip-tools.

**Reason.** Full exact pins make CI and local runs install the identical set without adding a
lock tool. A fresh virtual environment was checked to install exactly this set with a clean
`pip check`.

---

## D-003: CI actions pinned by commit SHA

**Decision.** Every third-party GitHub Action is referenced by full commit SHA, with the release
tag as a comment.

**Alternatives.** Referencing actions by tag (`@v7`).

**Reason.** Tags can be moved; a SHA cannot. Pinning keeps CI reproducible and stops an
upstream change from silently altering what runs.

---

## D-004: Third-party suites pinned as git submodules

**Decision.** riscv-tests and riscv-formal are git submodules under `third_party/`, each pinned
to a specific upstream commit.

**Alternatives.** Copying the sources into the repository; downloading them in scripts.

**Reason.** Submodules record the exact upstream version in the repository history, keep
upstream licensing and history separate from this project, and make updates an explicit,
reviewable change.

---

## D-005: Spike built from source at a pinned commit, outside the repository

**Decision.** Spike (`riscv-isa-sim`) is built from a recorded upstream commit and installed
under `$HOME/tools/spike`. The commit and `spike --help` version line are recorded in the tool
version report.

**Alternatives.** A distribution package; a submodule built inside the repository.

**Reason.** The co-simulation harness links Spike's libraries, so the exact Spike version must be
known and stable. No distribution ships a current build. Keeping the build outside the
repository avoids committing build outputs, and the recorded commit makes it reproducible.

---

## D-006: Bare-metal hello-world through HTIF

**Decision.** The Phase 0 smoke test is a bare-metal RV32IM program with its own startup code
and linker script. It prints and exits through the HTIF `tohost`/`fromhost` interface.

**Alternatives.** Running under the RISC-V proxy kernel (`pk`).

**Reason.** The project's firmware is bare-metal, so the smoke test exercises the same startup
code, linker script and toolchain flags the later tests use. It also avoids building and pinning
another tool.

---

## D-007: riscv-arch-test fetched by a script at a pinned commit, not a submodule

**Decision.** A committed script clones riscv-arch-test at a recorded `act4` commit into a tools
folder outside the repository, checks that the checkout matches the recorded hash, and the
ACT4-generated ELFs are built from there.

**Alternatives.** A submodule under `third_party/` (as for riscv-tests and riscv-formal); the
4.0.0 or 4.1.0 release tags.

**Reason.** Sail 0.16 support exists only on an untagged `act4` commit, so the pin is a commit
hash in any case. Unlike riscv-tests, the arch-test sources are never compiled into the
harness: they are a generator, with their own nested submodule, Ruby gems and Python
environment. Keeping that whole tree next to the other generator tooling, outside the
repository, keeps the project tree small. The recorded hash makes it as reproducible as a
submodule.

---

## D-008: ACT4 Python environment pinned from the upstream lock file

**Decision.** ACT4's Python packages are installed with pip into their own virtual environment
under `$HOME/tools/act4-venv`. Exact versions and the sha256 of every wheel come from the `uv.lock` file
in the pinned riscv-arch-test checkout. The `uv-build` backend, which that file does not have, is pinned in
the same way in `scripts/setup_act4_env.sh`. pip runs with `--require-hashes` and accepts only wheels.

**Alternatives.** Installing `uv` (or `mise`) and running `uv sync`, as upstream recommends;
adding ACT4's packages to the project's `requirements.txt`; installing without exact versions; exact
versions without hashes.

**Reason.** The lock file is part of the pinned commit, so the environment is reproducible from
the commit hash alone, and it changes only when the pin changes. Plain pip avoids adding a new
tool. A separate environment keeps the generator's dependencies out of the project's CI
environment, where none of them is needed. Without exact versions, pip would resolve the open
ranges in ACT4's package metadata (for example `pydantic>=2.12.5`) to whatever is newest on the
day of installation. A version alone does not fix the file that the index delivers; the hash does. A source
package would be built with tools that no list has, so it is refused.

---

## D-009: Tool version report regenerated and compared at each checkpoint

**Decision.** `scripts/tool_versions.sh` prints the version of every tool and package the
project depends on, and the committed copy lives in `reports/tool_versions.txt`. The output
contains no dates and no absolute paths. The checkpoint regenerates it and fails if it differs
from the committed copy or if any required tool is missing.

**Alternatives.** A report with a timestamp and the machine's paths; checking only that tools
exist.

**Reason.** A deterministic report can be compared byte for byte, so any tool upgrade shows up
as a reviewable diff instead of going unnoticed. Without dates or paths, the report only
changes when a version actually changes.

---

## D-010: Platform memory map follows Spike's default layout

**Decision.** RAM at `0x8000_0000` (also the reset PC), CLINT at `0x0200_0000`, PLIC at
`0x0C00_0000`, UART at `0x1000_0000` (spec section 2).

**Alternatives.** A project-specific map (for example RAM at 0); the DE10-Lite or the CNN SoC
map.

**Reason.** The same addresses then work in Spike, in OpenSBI's generic platform (M4) and in the
riscv-tests and compliance linker scripts, which already place code at `0x8000_0000`. Board
top-levels translate addresses outside the core, so the core always sees one map.

---

## D-011: Access faults come from a PMA check before the access

**Decision.** The core checks fetch and data addresses against a static region table before
issuing them, and raises access faults from that check. A bus error response is never expected
for an access that passed the check (spec section 2). Region bases and sizes are multiples of the
fetch block (and, from M3, of the cache line), so one check covers a whole block or line.

**Alternatives.** Raising access faults from the memory's error response.

**Reason.** Faults known before the access keep traps precise without waiting for a response: in
the in-order pipeline every exception is known by the end of EX, so MEM can be a clean commit
point; in the out-of-order core a store never needs to be undone. It also matches how real cores
check PMAs (and later PMP) before an access.

---

## D-012: In-order commit point at the MEM stage; CSR instructions restart the pipeline

**Decision.** In the 5-stage core, an instruction that enters MEM always completes. Traps, MRET,
CSR accesses and data requests happen in MEM. Every CSR instruction flushes the younger
instructions and refetches.

**Alternatives.** Taking traps in WB; forwarding CSR-read results; flushing only after CSR writes.

**Reason.** With all exceptions known by EX (D-011), MEM is the earliest point where nothing
older can still trap, so a store or CSR write there never has to be undone. Restarting after
every CSR instruction removes the CSR forwarding path and a stall case, costs little because CSR
instructions are rare, and matches the out-of-order core, where CSR instructions execute at the
ROB head.

---

## D-013: CSR set and write masks match the pinned Spike

**Decision.** The core implements exactly the CSRs that the pinned Spike provides for
`--isa=rv32im_zicsr_zifencei --priv=m --pmpregions=0 --triggers=0`, with the same reset values and
writable bits (spec section 4). These were measured by reading all 4096 CSR addresses and writing
all-ones and zero to each one that exists. The exceptions are `misa` (read-only in the core) and
the identification and counter values covered by sync rules. In particular, the core's
implemented `mhpmeventN` registers read fixed event IDs and its implemented `mhpmcounterN`
registers count and are writable, while on Spike both read zero whatever is written. Reads of
them are synced (rule S2), and self-checking programs check their values and writes.

**Alternatives.** A minimal CSR set (only what the ISA requires), with each difference from Spike
handled by syncing in the harness.

**Reason.** Every difference from the reference model is either a sync rule or a mismatch.
Matching Spike's legal WARL choices (for example the 6-bit `mcontext`, the fully writable
`mcause`, the read-only-zero trigger CSRs) costs a few flip-flops and keeps the sync list short
and easy to review. `misa` stays read-only because making the M extension switchable would add
real logic for no benefit; rule S6 covers it.

---

## D-014: Counters without Zicntr; custom events on mhpmcounters; minstret compared

**Decision.** M1 to M3 implement `mcycle`, `minstret` and `mhpmcounter3` up as M-mode CSRs, and
not the Zicntr user-level counters. Custom events (stalls, flushes) use `mhpmcounter3` and up,
with each `mhpmevent` reading its fixed event ID. Co-simulation gives Spike the core's `mcycle`
before each instruction that accesses it and syncs reads of the custom counters, but compares
`minstret`.

**Alternatives.** Zicntr (`cycle`, `time`, `instret`); custom counters in the custom CSR address
range; syncing `minstret` reads as well.

**Reason.** `time` needs a timer device, which arrives with the CLINT in M4. Benchmarks run in
M-mode and can read the M-mode counters directly. The `mhpmcounter` addresses exist in Spike,
while custom-range CSRs would trap there and need a harder sync. `minstret` is defined by the ISA
(instructions retired), so comparing it checks the core's retirement count on every read. A
difference is a real bug in the core or in Spike, and syncing it would hide that.

---

## D-015: RVFI port conventions

**Decision.** The RVFI ports carry the project's `o_` prefix inside the core, and the
riscv-formal wrapper and harness map them to the standard names. The port is always present; with
`RVFI_EN` = 0 it is tied to zero and its logic is removed. Packets are produced only at commit
(no rollback interface), `rvfi_order` is counted at commit, and a trap packet's `pc_wdata` is the
trap handler address (spec section 10). With `NRET` > 1, valid channels are contiguous from
channel 0 in program order, a trap packet is the youngest valid channel, and a serializing
instruction retires alone.

CSR fields follow the pinned riscv-formal (spec section 10.2). Every packet reports each
non-counter CSR's value before the instruction (`rmask` all ones), and the counters on packets
that address them. `wmask` is set only by an explicit CSR write (with the unlegalized written
value), by trap entry and by MRET. Counter increments are never reported as writes.

**Alternatives.** Standard `rvfi_*` names on the core; an `ifdef` around the ports; reporting
speculative packets with rollback; valid channels in any position, ordered only by
`rvfi_order`. For CSR writes: reporting the legalized value in `wdata`; reporting counter
increments in `wmask`; reporting CSR values only on packets that access them.

**Reason.** One naming rule for all core ports, and no conditional ports, keeps the interface
stable across builds. Commit-only packets give co-simulation and formal the same view, in program
order. Setting `pc_wdata` to the handler address keeps `rvfi_intr` for interrupts only, which is
what riscv-formal's PC checks expect. Contiguous, ordered channels let the harness step Spike
channel by channel without sorting, and match riscv-formal's rule that the highest channel wins
when two channels write the same register.

The CSR rules are the ones riscv-formal checks. Its `csrw` check asserts that every bit an
instruction sets or clears appears in the reported write, so a legalized `wdata` would fail it
for any write to a read-only bit. Its CSR semantics state that counters increment between
instructions, with `rdata` = `wdata` on packets that do not write them. Reporting every
non-counter CSR on every packet costs nothing in the in-order core and little in the
out-of-order core, where CSR state only changes at the ROB head. It lets co-simulation compare
the legalized result of each write at the next packet and catch a wrong CSR value even when no
instruction reads it.

---

## D-016: HTIF serviced on the data-memory interface; HTIF words synced in co-simulation

**Decision.** The harness acts on writes to the low word of `tohost` seen on the data port,
supports exit and the `write` syscall, and treats any other command as fatal. It reads the high
word of `tohost` when the low-word write is performed, and relies on stores reaching the data
port only after they commit. In co-simulation the `tohost` and `fromhost` words are a synced
region (rule S4), and Spike's own HTIF is not used (spec section 6).

**Alternatives.** Servicing HTIF from RVFI retirement; letting Spike's HTIF run alongside.

**Reason.** Acting on the memory write works with co-simulation off and does not depend on
retirement timing. The number of times a program polls `fromhost` depends on timing, so without
the sync rule the core and Spike would run different numbers of loop iterations and mismatch. One
host avoids servicing the same command twice.

---

## D-017: Co-simulation sync rules are a closed, logged list

**Decision.** Spike's state is overridden only by rules S1 to S8 (spec section 11.3). Every
override is logged with its rule, and the run summary counts them. Spike runs with exactly the
core's RAM, without a device tree (so without boot ROM, CLINT, PLIC or UART) and without a debug
module, and starts from the core's reset state at `RESET_PC`.

Rule S1 sets Spike's `mcycle` to the core's value *before* the step, taken from the RVFI
`mcycle` field, instead of copying the result register after it. Rule S2 copies the result
register of custom counter and event reads, and writes to those registers are not compared.

**Alternatives.** Copying any differing CSR value; comparing only registers and PC. For
`mcycle`: copying the core's `rd` into Spike's `rd` after the step, with extra rules for
read-modify-write instructions and for the value written.

**Reason.** A short, explicit list makes every non-compared value reviewable. Logging each
override means no instruction is silently skipped. Setting `mcycle` before the step covers
plain reads, writes and read-modify-write forms (`csrrs` with a nonzero `rs1`) with one rule:
Spike computes the read value, the new value and the written value from the same starting
point as the core, so all of them are still compared. Copying `rd` after the step would leave
the written value unchecked. The custom counters are not on the RVFI port and read zero on
Spike, so co-simulation has nothing to compare their writes against; directed self-checking
programs cover them.

Removing Spike's devices keeps `mip` at 0 on both sides, so M1 to M3 need no `mip` sync at all
(if the CLINT cannot be removed, setting its `mtimecmp` to all ones has the same effect).
Removing the boot ROM and debug module makes their address ranges fault on Spike as they do on
the core, so random programs and the PMA tests need no excluded ranges. Sizing Spike's RAM to the
core's does the same for addresses past the end of RAM.

---

## D-018: Branch recovery with RAT checkpoints; commit-time recovery from the committed RAT

**Decision.** Each in-flight conditional branch and JALR saves the speculative RAT and the free
list head pointer (`BR_CHECKPOINTS` = 4) as they are after the branch's own rename, including a
JALR's `rd` mapping and, in a 2-wide group, only the instructions up to and including the
branch. A mispredict restores both in one cycle. JAL is redirected at decode and takes no
checkpoint and no branch-unit slot. A rename group with two checkpointing instructions is split
so that each group has at most one. Exceptions and other commit-time flushes copy the committed
RAT and the committed free list head. The free list is a circular buffer, and commit returns
each instruction's previous mapping.

**Alternatives.** Walking the ROB backwards to undo mappings (no checkpoint storage, but recovery
takes cycles proportional to the number of squashed instructions); a free bit-vector with
per-branch copies. Checkpointing the state before the branch's rename; resolving JAL in the
branch unit with a checkpoint like other branches; two checkpoint write ports so two branches
can rename in one group.

**Reason.** Mispredicts are frequent, so one-cycle recovery matters for IPC, and four 32-entry
6-bit RAT copies are small. With a circular free list, restoring the head pointer frees every
register allocated after the branch without tracking them one by one. Recovery from the
committed RAT is simple and exact for the rarer commit-time flushes.

The branch survives its own mispredict and later commits, so the restored state must contain its
own effects: a checkpoint taken before a JALR's rename would drop its `rd` mapping and hand its
destination register back to the free list while it is still in use. JAL's target needs no
register, so resolving it at decode saves a checkpoint, a branch-queue entry and a branch-unit
cycle for every call and unconditional jump, and costs only a short decode redirect. Allowing one
checkpoint per group keeps a single checkpoint write port and a single slot-0 intermediate RAT
state; groups with two branches are rare enough that splitting them costs little, and Phase 6
measures how often it happens.

---

## D-019: Serializing instructions execute alone at the ROB head

**Decision.** CSR accesses, ECALL, EBREAK, MRET, FENCE, FENCE.I, WFI, and in M4 SFENCE.VMA and
the atomics, wait for the ROB head with the store queue drained, execute and commit alone, then
flush the younger instructions.

**Alternatives.** Renaming CSRs or executing them speculatively; letting younger instructions
continue past a FENCE.

**Reason.** These instructions are rare, and their side effects (counters, trap state, ordering)
are much easier to get right, and to verify against Spike, when nothing else is in flight. A
counter read at the head sees exactly the older retired instructions.

---

## D-020: A-extension hooks in the M2 load/store unit

**Decision.** From M2, queue entries carry a type field, and the store-drain path is a commit-time
port that can read, write, or read then write while holding the data port. M4 adds LR/SC and
AMOs as serializing operations through that port, with one reservation register in the LSU (spec
section 8.8).

**Alternatives.** Adding atomics later with a separate path around the queues; performing AMOs at
execute.

**Reason.** The queues and commit logic do not need to be restructured in M4, which was a project
requirement. Executing atomics at the head with the store queue drained makes ordering (`aq`,
`rl`) trivial on a single hart and keeps the reservation logic small.

---

## D-021: riscv-formal on a reduced out-of-order configuration

**Decision.** riscv-formal runs on the out-of-order RTL with reduced sizes (ROB 8, 40 physical
registers, 2-entry queues, 2 checkpoints) and alternative arithmetic for multiply/divide. The
number of ALUs stays at the default of 2, because it changes the select and wakeup logic, not
only a size; if that makes the proofs too slow, it is recorded as a gap.
Block-level SymbiYosys properties cover the default sizes as well (spec section 12).

**Alternatives.** Running riscv-formal on the default configuration at a shallow depth; formal on
blocks only.

**Reason.** Bounded checks need a depth longer than the longest fetch-to-retire path, which grows
with the ROB size. With a 64-entry ROB that depth is out of reach, while the reduced
configuration still exercises full, empty, wrap-around and checkpoint-exhaustion behavior in the
same logic. Co-simulation and the block-level proofs cover the default sizes.

---

## D-022: Interrupt-pending bits in co-simulation (M4, preliminary)

**Status.** Preliminary: the M4 interrupt design is completed in Phase 10, and this record is
revised then.

**Decision.** Spike runs without interrupt sources of its own. In M4, every read of `mip` or `sip`
takes the device-driven pending bits MSIP, MTIP and MEIP from the core's `rd` value, and
compares the bits that software can write (rule S5, spec section 11.3). The copied bits go into
Spike's `rd` only, never into its `mip` state, so Spike never sees a pending interrupt by
itself. The PLIC's part of SEIP cannot be taken from `rd`: the value read is the OR of the
software-writable SEIP bit and the PLIC's line, so `rd` does not show which one is set. Phase 10
takes the line from a separate harness signal. Interrupts are injected into Spike only when the
core takes one (rule S8).

**Alternatives.** Copying the core's interrupt lines into Spike's `mip` on every step; copying
the whole `mip` value on every read.

**Reason.** If Spike saw the pending lines directly, it would take an interrupt at the first
instruction boundary after the line rises, while the core takes it a few instructions later,
when the request reaches the ROB head. Every such interrupt would then be a false mismatch.
Copying only the device-driven bits keeps the comparison on the bits software controls. A
software write to SSIP or STIP is then still checked against Spike.

---

## D-023: riscv-formal CSR checks on an explicit CSR list

**Decision.** The riscv-formal checks configuration lists the CSRs on the core's RVFI port
explicitly and does not use riscv-formal's `csr_spec` default set. The checks are `csrw` for each
listed CSR, `csr_ill` on one unimplemented address per address block, `csrc_inc` and `csrc_upcnt`
on both `mcycle` and `minstret`, `csrc_const` on `misa`, `csrc_zero` on the reserved `mstatus`
bits and `csrc_any` on `mscratch` (spec section 12.1).

In the pinned source, `csrc_inc` checks that a later read of the low half is not smaller than an
earlier read (or than the value written, if the earlier instruction wrote the counter).
`csrc_upcnt` assumes the counter is never written and checks that a later read of the low half
is strictly greater; it also applies to `minstret`, because the earlier reading instruction
retires. Neither check reads the high half or sees a carry (`csrc_upcnt` assumes the low half
stays below `0xF000_0000`), so the high halves are covered by `csrw` and by co-simulation and
the self-checking counter programs.

**Alternatives.** The `csr_spec` default set, which requires RVFI CSR fields for all 29
`mhpmcounter` and `mhpmevent` registers and the identification CSRs; `csr_ill` on all unimplemented
addresses.

**Reason.** The default set would add more than 60 RVFI CSR field groups whose values are either
constant or synced, so formal would only check the port wiring. The co-simulation sweep (CSR-1)
already compares every address and every write mask with Spike. One `csr_ill` check per address
block catches a decoder that accepts a whole range, without thousands of near-identical proofs.

---

## D-024: Harness memory model performs requests at acceptance

**Decision.** Each core memory port has its own model (`tb/harness/mem_port.cpp`) over one
shared RAM. `ready` is drawn at random at the start of each cycle, independent of the request.
A request is performed on the RAM in the cycle it is accepted, and its response is queued with a
random latency and returned in request order. The model checks the core's side of the protocol
(spec 3.3): a stalled request must stay unchanged and must not be withdrawn, at most
`*_MAX_OUTSTANDING` requests may be in flight at each clock edge (a response frees its slot in the
cycle it is presented, so a request at the limit in that cycle is accepted), addresses must be
aligned (to the fetch block on
the instruction port, to the access size on the data port), and write strobes must match the size
and address. An address outside RAM is a fatal harness error, not an error response.

**Alternatives.** Performing requests when their responses are returned; deriving `ready` from
the request; driving `rsp_err` for addresses outside RAM; freeing a slot only in the cycle after
its response.

**Reason.** Performing at acceptance makes a write visible to every later request on either
port, which is what spec 3.3 promises, without having to order the two ports' response queues
against each other. A `ready` that does not depend on the request avoids a combinational path
from core outputs to core inputs through the harness, so the core cannot hide a loop behind it.
The core's PMA check stops every access outside a region before it is issued (spec section 2),
so a request outside RAM is a core bug and the run stops at it. Freeing the slot in the response
cycle is the more permissive rule for the core: a core may use it to keep a port busy at the
limit, or wait a cycle and avoid a combinational path from the response to the request; the
memory accepts both.

---

## D-025: Stub core replays records generated from the test program

**Decision.** The harness is tested on a stub core with the core's port list
(`tb/harness/stub/stub_core.sv`). It replays retirement records, but fetches each instruction
over the instruction port and performs each load and store over the data port, so the ELF
loader, the memory models and HTIF are exercised end to end. The records and the expected
RVFI traces are produced by `tb/harness/stub/make_seq.py`, which runs the test program on a small
model of the RV32I instructions it uses, with an HTIF host that answers at once, like the
harness. Fault switches in the stub (`+stub_fault=`) break the RVFI stream on purpose, so the
harness stream checks and the trace comparison are shown to fail.

**Alternatives.** Generating the records from Spike's commit log; a stub driven entirely from
C++ without a Verilated top level.

**Reason.** Spike's own HTIF host answers a syscall only every few thousand instructions, so its
log of the console poll loop does not match what the harness does, and the log would have to be
edited. The model only needs the dozen instructions the stub programs use, and every value it
produces is checked against the RAM contents the stub reads back. A Verilated stub with the real
port list tests the code that unpacks `NRET` channels from Verilator's packed ports, which a C++
stub would bypass. The Spike-based replay belongs to batch 2b, where Spike is linked.

---

## D-026: Harness exit status and program requirements

**Decision.** The harness exits with 0 when the program exits with code 0, 1 when it exits with
a nonzero code, 2 at the cycle limit, and 3 on a harness error (bad ELF or option, memory
protocol violation, access outside RAM, unsupported HTIF command, RVFI stream error). Console
output goes to stdout, harness messages to stderr, the RVFI trace to a file. Besides the HTIF
symbols of spec section 6, the loader requires the ELF entry point to equal `RESET_PC`, loadable
segments to lie entirely in RAM, and a 32-bit little-endian RISC-V executable.

**Alternatives.** Returning the program's exit code directly, as Spike does; ignoring the entry
point.

**Reason.** Separate statuses let scripts tell a failing test from a broken run without parsing
messages. The core always starts at `RESET_PC`, so an ELF with another entry point would run
from the wrong address on the core and from its entry point on Spike; rejecting it at load time
gives a clear message instead of a confusing mismatch.

---

## D-027: Verilator pinned to a release built from a clean source tree

**Decision.** The project uses Verilator v5.054 (tag commit `bbb60a40`), built from a clean checkout
of that tag by `scripts/build_verilator.sh` and installed under `$HOME/tools/verilator`, which
`scripts/tool_env.sh` puts ahead of the OSS CAD Suite on `PATH`. The same script builds Verilator in
CI, where the result is cached under a key derived from the script, so local runs and CI use the
same version. The script refuses a modified source tree and checks that the installed version
string names the release without the "(mod)" mark. The tool version report records the pinned
commit, the checked-out commit and whether the tree is clean.

**Alternatives.** The Verilator in the pinned OSS CAD Suite release (2026-11-01), installed in CI
from the same archive; a distribution package; a submodule built inside the repository.

**Reason.** The OSS CAD Suite build is a development snapshot (5.053, one commit before the v5.054
tag) built from a modified tree, so its exact source cannot be identified. Distribution packages on
the CI runner are older than the 5.036 the project requires. A tagged release built from a clean
tree is reproducible, and the version check makes a wrong or modified build fail at once.

---

## D-028: The harness drives Spike's processor directly

**Decision.** The harness constructs Spike's `processor_t` itself and implements Spike's memory
interface (`simif_t`), instead of constructing Spike's whole simulator (`sim_t`). Spike gets its
own copy of RAM, of the core's size, and nothing else. Spike's commit log, kept in its state,
gives the registers, CSRs and memory accesses of each instruction; a trap is recognized by the
trap entry writes of `mepc` and `mcause` together, which no single CSR instruction can make. The
HTIF words are served through the memory interface's device path, page by page, so that rule S4
applies to them while the rest of each page behaves as RAM.

**Alternatives.** `sim_t` with the device tree and debug module disabled, and the spec 11.1
fallbacks for the CLINT; splitting Spike's RAM into separate regions around the HTIF words.

**Reason.** With its own memory interface the harness controls every address Spike can reach:
there are no devices to disable or work around, the RAM size is exactly the harness's, and no
address range has to be excluded from testing. Device-path pages also avoid splitting RAM, whose
regions Spike requires to be whole 4 KiB pages.

---

## D-029: Co-simulation on by default; mismatch is exit status 4

**Decision.** Every harness run checks against Spike unless `--no-cosim` is given. A mismatch
ends the run with exit status 4, separate from harness errors (3). `--no-sync RULE` disables one
sync rule, for tests that show the rule is needed.

**Alternatives.** Co-simulation as an opt-in option; reporting mismatches as harness errors.

**Reason.** Checking is the purpose of the harness, so turning it off should be the visible
choice. A separate status lets random-program sweeps tell a core bug (mismatch) from a broken
run. Without a way to disable a rule, a test could not show that a passing run depends on it.

---

## D-030: Stub records carry every RVFI field; errors are injected in the stub

**Decision.** Each stub record holds all RVFI fields, including the CSR fields, computed by the
sequence generator's model under the rules of spec 10.2; the stub copies them to the port.
Errors are injected by the stub (`+stub_inject=<field>`, `+stub_inject_order=<n>`,
`+stub_inject_xor=<bits>`), which flips bits of one field of one packet. Values that depend on
timing on a real core (`mcycle`, the custom counters) are made up by the model, so that the sync
rules have work to do.

**Alternatives.** A stub that computes the CSR fields in RTL; corrupting packets in the harness
after they leave the core.

**Reason.** Keeping the stub a plain replayer keeps its RTL small and leaves the CSR behavior in
one place, the model, which is checked against Spike on every run. Injecting at the core's port
tests the whole path the real cores use, from the RVFI signals through the harness to the
checker.

---

## D-031: Harness tests in CI with cached tool builds

**Decision.** The fast CI workflow has a harness job: it builds Verilator and Spike with the same
scripts as the developer machine (`scripts/build_verilator.sh`, `scripts/build_spike.sh`),
caches each installation under a key made from its build script and the runner image, then runs
the harness lint and all harness tests. The RISC-V cross compiler comes from the runner's
distribution packages.

**Alternatives.** Running the harness tests only on the developer machine; a container image with
the tools prebuilt.

**Reason.** Every push then checks the harness and the lockstep checker against the pinned tools.
The cache keeps the long tool builds to the first run after a version change. A container image
would be one more artifact to build, publish and pin. The cross compiler version only affects
test programs, which are built and checked in the same job.


---

## D-032: Short illegal encodings report 16 instruction bits

**Decision.** When the two low bits of a fetched word are not `11`, `mtval` and `rvfi_insn` hold the
low 16 bits of the word, zero-extended (spec section 1.1).

**Alternatives.** Reporting the full 32-bit word, with an exception in the co-simulation checker for
these encodings.

**Reason.** Such a word is a 16-bit instruction by its length encoding, whether or not the C
extension is implemented. The privileged specification asks for the bits of the faulting
instruction in `mtval`, and riscv-formal requires the upper bits of `rvfi_insn` to be zero for a
shorter instruction. Spike reports 16 bits for both. Following them costs a 16-bit mask, and the
checker keeps comparing both fields without an exception.

---

## D-033: PMA table parameters; the harness takes the RAM size from the build

**Decision.** The PMA table is set by four core parameters: `PMA_REGIONS`, and the packed arrays
`PMA_BASE`, `PMA_SIZE` and `PMA_ATTR` (read, write, execute, I/O). The simulation top level has a
`RAM_BYTES` parameter that sets the size of the RAM region, and the harness is compiled with the
same value. For a core with a PMA table, the harness rejects a `--ram-bytes` that differs from it.

**Alternatives.** A run-time input to the core for the RAM size; keeping `--ram-bytes` free and
trusting the user to match it.

**Reason.** Packed arrays keep one entry per region and need no index arithmetic in the core. They
work as parameters in Verilator, in Quartus and in Yosys with the slang reader; Yosys's built-in
reader rejects them (decision D-039). Vivado is checked when it is installed for the Artix-7. The core's table is
fixed at elaboration, as in hardware. If the memory model and Spike used another size, an access
between the two limits would fault on one side only, and the mismatch would look like a core bug.
Rejecting the option makes the cause visible at once.

---

## D-034: The run ends after the exit store's packet is checked

**Decision.** After the HTIF exit write, the harness keeps clocking the core until the RVFI packet of
that store has been checked, for at most 1000 cycles. It recognizes the packet by counting: the run
ends when as many packets with a store to the low word of `tohost` have been checked as such stores
have been performed on the data port.

**Alternatives.** Stopping at the write (the behavior until now); running a fixed number of cycles
more; ending the run when the packet of the exit store retires instead of at the write.

**Reason.** In the in-order core a store writes memory from MEM and is reported from WB, so stopping
at the write leaves the last instructions of every program unchecked. A fixed number of cycles
depends on memory latency. Counting works for both orders: on the out-of-order core and the stub, a
store's packet comes before its write, so the run ends at the write as before.

---

## D-035: A failed assertion has its own exit status

**Decision.** The harness ends a run with status 5 when an assertion fails in the simulation, and
prints the last packets. A test-only option, `--drive-irq`, holds one interrupt input at 1.

**Alternatives.** Verilator's default, which ends the process with status 1; reporting it as a
harness error (3).

**Reason.** Status 1 means that the program itself reported a failure, so Verilator's default would
make a broken invariant in the RTL look like an ordinary failing test. Status 3 means that the run
itself is broken, while a failed assertion is a finding about the core. The interrupt inputs are
unused until M4 and the harness holds them at 0, so without a way to drive one, the assertion on
them could never be seen to fail.

---

## D-036: At most one stall counter counts in a cycle

**Decision.** Each cycle adds to at most one of the four stall counters. If several causes hold, the
oldest stalled instruction decides: data memory, multiply/divide, load-use, fetch (spec section
5.2). The tests check exact counts for the two flush counters only, and relations for the stall
counters.

**Alternatives.** Counting every cause that holds in a cycle; exact expected values for the stall
counters.

**Reason.** The performance study needs a stall breakdown whose parts add up. If causes were counted
independently, a cycle in which a slow load and a fetch miss overlap would count twice. The oldest
stalled instruction is the one that holds up retirement, and removing a younger cause would not make
the core faster in that cycle. Stall cycles depend on memory delays, and no test may depend on
latencies, so the tests check what holds for any delay.

---

## D-037: Multiply as one pipelined 33 x 33 product, divide one bit per cycle

**Decision.** Multiply is a single 33 x 33 bit signed `*`, with the operands extended by sign or by
zero for MULH, MULHSU and MULHU, and pipeline registers that synthesis moves into DSP blocks. It
takes 4 cycles and is fully pipelined. Divide and remainder take 33 cycles, one bit per cycle,
without an early exit.

**Alternatives.** An iterative multiplier that adds four 17 x 17 partial products, one per cycle,
on one DSP block; a divider that ends early for small operands or produces more bits per cycle.

**Reason.** The single product has far less RTL to get wrong: no partial-product alignment, no sign
correction and no state machine. It uses more DSP blocks, and these are plentiful on the Artix-7,
the target from Milestone 2 on. A pipelined multiplier also lets the out-of-order core start one
multiply per cycle without a new unit. Divides are rare, so a small divider with a fixed latency is
enough. An early exit would add a case to verify for each operand size.

---

## D-038: Source register values compared in co-simulation

**Decision.** The checker compares `rvfi_rs1_rdata` and `rvfi_rs2_rdata` with Spike's register values
before the step, using the register numbers the core reports (spec section 11.2).

**Alternatives.** Leaving source values to riscv-formal, as before; decoding the register numbers in
the checker and comparing them as well.

**Reason.** A wrong forwarded operand does not always change the result: a comparison may give the
same answer, and a masked or shifted-out bit disappears. Comparing the operand itself finds the
error at the instruction that read it. Spike's values are already read for the trace. A second
decoder in the checker would only add the source numbers, which riscv-formal checks for every
instruction.

---

## D-039: Yosys reads the RTL with the slang reader

**Decision.** `scripts/check_rtl.py` reads the RTL into Yosys with `read_slang`, the reader plugin
that comes with the pinned OSS CAD Suite. The formal runs of Phase 3 will read the core the same way
and their property files with the built-in reader.

**Alternatives.** Yosys's built-in SystemVerilog reader, with the RTL restricted to what it accepts.

**Reason.** The built-in reader rejects constructs that the other tools accept: a package import in a
module header, `return` in a function, and parameters that are arrays of packed vectors, which the
PMA table uses (D-033). Working around them would make the RTL harder to read for the sake of one
tool. The slang reader accepts the project's style and the checks still find latches and
combinational loops; a test keeps one broken module for each rule. Quartus accepts most
of the same style, with four limits found by trial (bug log entry 10): generate blocks need the
`generate` keyword, `$error` for parameter checks must be left out for Quartus, struct patterns with
member names are not used, and functions do not read a module's arrays. A
small bounded proof with the module read by slang and its properties by the built-in reader passes,
and fails for a wrong property. The cost is that the check needs the plugin, so CI installs Yosys
from the same pinned release and not from a package.

---

## D-040: Fetch reserves buffer space before it issues a request

**Decision.** The fetch unit issues a request only while the requests in flight plus the buffered
instructions are fewer than `IMEM_MAX_OUTSTANDING`, using the counts at the start of the cycle. After
a redirect it counts how many responses are stale and drops that many, the oldest first. A request
that waits for `ready` when a redirect arrives stays on the bus, and the target is kept beside it
(spec section 7.1).

**Alternatives.** Issuing in the cycle in which a response frees a slot; a larger buffer than the
limit; a tag or epoch bit on every request; waiting for all old responses before the first request
for the target.

**Reason.** The memory protocol has no `ready` for responses, so space must exist before the request
goes out. With registered counts, no path runs from a memory response to a memory request in the same
cycle, which matters once caches sit on the port. The cost is one lost cycle in three when the memory
takes two cycles, and none when it takes one. Responses come in order, so a count identifies the
stale ones; tags would add ports and store the same information. Waiting for the old responses
would lengthen every taken branch.

---

## D-041: Unit tests keep deliberate errors, and the instruction model is checked against Spike

**Decision.** Every block test has a list of deliberate RTL errors. The test applies each one to a copy
of the source and requires the block's tests to fail with the expected message. A change that does
not build, or that no longer matches the source, is a failure of the test itself. The Python model
used by the decoder, ALU, branch and multiply/divide tests is compared with Spike on random single
instructions (`tb/harness/spike_exec.cpp`).

**Alternatives.** Trying errors by hand once; relying on the mutation tests of Phase 3; checking the
blocks directly against Spike.

**Reason.** A test that cannot fail looks the same as one that passes. Keeping the errors shows on
every run that the tests still find them after later changes. The model and the RTL are written from
the same reading of the ISA, so a misreading would pass a comparison between the two; Spike is
independent. The model runs without Spike in the simulation, so block tests stay small and can reach
unit-level cases such as back-pressure and flushes that no instruction stream controls.

---

## D-042: Effects happen when an instruction leaves its stage

**Decision.** Each stage of the in-order core has one valid bit and one "go" signal: it goes when it has
finished and the next stage is empty or goes too. Register writes, CSR accesses, traps, redirects and
counter events happen only in the cycle in which the instruction goes. The data request is the one
exception: it is sent as soon as the instruction is in MEM, and a flag records that it was accepted.
Operands that become available while an instruction waits in EX are kept in the ID/EX register (spec
section 7.2).

**Alternatives.** One stall signal for the whole pipeline; sending the data request only when WB is
empty; a buffer for data responses.

**Reason.** With random memory delays any stage can wait for any number of cycles. If an effect were
tied to "the instruction is in the stage", each one would need its own protection against happening
twice. A global stall would hold up instructions that could finish and would put every wait condition
on every register. Sending the request early keeps one load or store per cycle when the memory
answers in one cycle, with two requests in flight when it does not. Since only MEM and WB can have a
request in flight and responses come in order, each response finds its instruction in WB, and no
buffer is needed.

---

## D-043: A harness build without the RVFI port

**Decision.** The harness has a variant of the core with `RVFI_EN` = 0. It must be run with
`--no-cosim`, and the run ends at the exit store. Assertion SVA-3 checks every RVFI output in it.

**Alternatives.** Checking the disabled port only with lint and synthesis; turning co-simulation off
silently for such a build.

**Reason.** The FPGA builds use this configuration, so it must run programs and not only elaborate.
Without packets nothing is compared, and that must be the user's visible choice (decision D-029).

---

## D-044: Mutants of the core are part of the harness tests

**Decision.** `tb/harness/tests/mutants.py` lists changes to the core. The tests build each changed core
and require a named program to stop with the expected message. An assertion on the core counts as done
only when a mutant, or a driven input, has made it fail.

**Alternatives.** Trying each error by hand once; waiting for the mutation tests of Phase 3.

**Reason.** The same as for the block tests (decision D-041): a check that cannot fail looks like one
that passes, and later changes to the core or the tests could disable it unnoticed. The Phase 3 mutants
extend the same list. An unchanged mutant is not built again, so repeated runs stay short.

---

## D-045: Core registers start at random values in the program runs

**Decision.** `scripts/core_programs.py` and the mutant tests start the simulation with random values in
every register and memory array of the design (`+verilator+rand+reset+2`). The run's seed sets them.

**Alternatives.** Verilator's default, in which everything starts at 0; a unit test only.

**Reason.** With everything at 0, a register whose reset is missing already holds its usual reset value,
so the error cannot show. The mutant `hpm_counters_not_reset` passes the reset value program with the
default and fails it with random values. Some registers have no reset by design and hold random values
too: the contents of the pipeline registers (`ex_q`, `mem_q`, `wb_q`), the fetch buffer (`buf_q`) and the
data registers of the multiply/divide unit. The valid bits, counts and busy flags that guard them are
reset, so their contents must not be used before they are written; a use can show as a mismatch.

---

## D-046: Values copied from the core are checked by programs and an assertion

**Decision.** Reads of `mcycle`, the custom counters, `mhpmevent` and `marchid` are copied from the core
into Spike (spec section 11.3). Self-checking programs compare them in software. Flush counts must equal
the number of events. Stall counts, which depend on memory delays, are checked by bounds in the programs
and exactly by an assertion: a cycle in which no instruction moves from ID to EX counts as one kind of
stall, and only one.

**Alternatives.** A cycle-accurate model of the counters in the harness; exact stall counts in the
programs for one fixed delay setting.

**Reason.** Exact counts in a program would be hard-coded latencies and would not hold on the
out-of-order core. A model would repeat the pipeline control and its mistakes. The assertion needs no
delays: it states what the counters mean.

---

## D-047: RTL checks cover the configurations that are built

**Decision.** `rtl/configurations.txt` lists parameter values and macros. `scripts/check_rtl.py` runs lint
and Yosys on these besides each module's defaults: the core without RVFI (FPGA), with the arithmetic of
riscv-formal, and in its smallest configuration.

**Alternatives.** Defaults only; every combination of parameters.

**Reason.** Code that is off by default is otherwise first compiled in Phase 3 or 4, where an error
costs more. Every combination would take long and mostly check configurations that nobody builds.

---

## D-048: The core's program results are a committed report

**Decision.** `reports/core_programs.txt` has one line per program, delay profile and seed, and the git
tree hash of `rtl/`. The phase 2 checkpoint runs everything again and requires the same text. The script
refuses to write a report when `rtl/` has uncommitted changes or git fails.

**Alternatives.** Only the totals; a hash of the whole repository.

**Reason.** The same seeds give the same delays and packets, so any difference means that the core, a
program or the harness changed. The hash of `rtl/` alone does not change when only documents do.

---

## D-049: The programs that the ACT4 gems use are pinned, and the gems install offline

**Decision.** `scripts/setup_act4_gems.sh` downloads the 74 gems of the framework's lock file and the
four programs that the `udb` gem runs (z3, espresso, eqntott and must), and checks each against a
sha256: that of the lock file for the gems, values in the script for the programs. Bundler then
installs from these files in frozen mode with every connection blocked. The ACT4 runs use the same
environment.

**Alternatives.** Letting the gem's installer download the programs; keeping a copy of them in the
repository; building them from source.

**Reason.** The installer compares a program only with a checksum file of the same release, which can
be changed together with the program. When the gem misses espresso, eqntott or must at run time, it
downloads it without any check. With the connections blocked, a missing program is an error in both
cases. The checkpoint shows this for each of the four.

---

## D-050: Every formal check has a depth guard

**Decision.** `scripts/formal_checks.py` runs each riscv-formal check a second time with its assertions
turned into cover statements (Yosys `chformal -coverenable`). Each must be reached at the depth of the
check, after the slow memory paths listed in spec section 12.1. Assertions that this core cannot reach
are listed with a reason in `tb/formal/check_list.py`, and the list must be exact. The depths come from
these traces.

**Alternatives.** SymbiYosys's own check that the assumptions can be met; one depth chosen by hand for
all checks; relying on the mutants.

**Reason.** SymbiYosys finds a small depth only where a check assumes its trigger, as the instruction
checks do. The register check asserts only if the register was written before: at depth 5 it passes on
a core whose forwarding from MEM is removed, because no second instruction has retired yet. The guard
reports both of its assertions as not reached. A mutant alone would not show the same: it proves that
one error is found, not that every assertion was tested. The slow paths are required because an
assertion reached only with an ideal memory says nothing about stalls and dropped responses.

---

## D-051: The proofs use the real register file and the region table of the specification

**Decision.** riscv-formal gets the regions of spec section 2 through `RISCV_FORMAL_PMA_MAP`, in a module
written from the specification. A misaligned data access is not allowed at any address there. The
register file is not replaced by a black box.

**Alternatives.** Restricting the solver to addresses in RAM; `RISCV_FORMAL_ALIGNED_MEM`; replacing the
register file for the instruction checks.

**Reason.** Restricting the addresses would leave out the access faults. riscv-formal's option for aligned
memory makes its models work on whole words, while the core reports the bytes that an instruction
accesses; without it they expect a misaligned access to succeed. A separate table keeps the proof independent
of the parameters of the core. With the register file in the proof the register check, the slowest one,
takes about a minute.

---

## D-052: Formal mutants that report a wrong order

**Decision.** The mutants for `pc_bwd`, `causal` and `causal_mem` change `rvfi_order` and not the core.
The other consistency checks have a mutant of the core itself.

**Alternatives.** One mutant for several consistency checks; no mutant for these three.

**Reason.** The three checks look for an instruction that retired before one it depends on. A core that
retires one instruction at a time, in order, cannot do that, so on this core the checks only guard
the order numbers. They become real checks of the pipeline on the out-of-order core, and must be seen to
work before.

---

## D-053: No riscv-dv

**Decision.** Random programs come from the in-house generator only. riscv-dv and PyVSC are not added.

**Alternatives.** riscv-dv's Python generator with Python 3.14, or in an environment of its own with
Python 3.12.

**Reason.** riscv-dv pins versions of PyBoolector and pandas that have no package for Python 3.14, and its
own tests run on 3.12. Apart from an import fix, its Python generator has not changed since January 2023.
The loss is a second, independent generator. riscv-tests, the compliance suite and riscv-formal are the
independent sources instead, and the in-house generator is written from the ISA manual, not from the
RTL or the Python models of the unit tests.

---

## D-054: `csrc_inc` runs with a patch

**Decision.** riscv-formal's `csrc_inc` check has a fault: it rejects correct runs. The patch
`tb/formal/patches/csrc_inc_remembers_a_write.patch` corrects it in the generated copy of the checks, and
adds an assertion: after a write, the next read of the counter is not below the written value. The
submodule is not changed. A patch that does not apply exactly, for example because riscv-formal has
corrected the fault, ends the run.

**Alternatives.** The check as it is, which fails on this core; a check of our own; no `csrc_inc` check,
because `csrc_upcnt` covers traces without writes.

**Reason.** The fault is in riscv-formal, not in the core. The counterexample is a correct run: one
instruction reads 9 from `mcycle` and writes 2, and the next one, four cycles later, reads 5. The ISA
defines a write to a counter as taking the place of that cycle's increment, so the counter goes on from
2. The check does allow a smaller value if the earlier instruction also wrote the counter, but it clears
its record of the write (`csr_written`) in every cycle and not at the next read. It therefore only
knows of a write in the cycle just before the check, and rejects a legal write that is read back later.
The patch moves that one line into the branch in which a new read replaces the stored values. A test of
the runner shows that the check without the patch still fails on the correct core and passes with it.

**The added assertion.** riscv-formal's own assertion is unchanged. It also accepts any value that is not
below the earlier read, so it does not find a core that ignores a write to `mcycle` or `minstret` and
keeps counting. The other counter checks do not find it either: `csrw` compares the instruction with the
value that the RVFI port reports for it, not with a later read, and `csrc_upcnt` assumes that there is no
write. The second assertion closes this gap. It only adds a requirement, so it cannot hide an error that the
first one finds. The check assumes that the written value has bit 31 clear, so the low half does not
wrap within the depth of the check.

The patched check finds counters that count down and counters that ignore a write, on both `mcycle` and
`minstret`.

---

## D-055: Free values in the proofs

**Decision.** The proofs replace values that a check does not depend on by free ones with Yosys
`cutpoint`, as listed in `tb/formal/check_list.py`. All proofs use the Boolector solver.

**Alternatives.** The complete core in every proof; the model checkers of ABC, BtorMC and rIC3, and the
solvers Bitwuzla and Yices; smaller depths.

**Reason.** The time of the register check grows about 2.5 times with every cycle of depth. On the
complete core at depth 15 it did not finish in 150 seconds with Boolector, ABC or BtorMC. With free
results of the ALU, the loads and the CSR reads it takes about a minute at the depth that the guard
requires. A free value can only add behavior, so it can make a check fail on a correct core but cannot
make it pass on a wrong one. The first was seen once: with a free `mepc` the PC could be misaligned, and the branch check failed. A
free value of fetched instructions made the register check slower, so the fetch unit stays.

---

## D-056: The formal checks run in two CI jobs

**Decision.** The `full` workflow divides the formal checks between two jobs that run at the same time. Each
takes every second check of the list (`--share K/N` of `scripts/formal_checks.py`) with its depth guard
and mutants.

**Alternatives.** One job with a longer limit; one job for the proofs and one for the guards and mutants;
lists of checks written by hand.

**Reason.** One job could come close to its time limit on a slow machine. Neighbours in the list are checks
of the same kind and take about the same time, so taking every second one gives two nearly equal halves
without a list to maintain. The runner accepts a mutant only if the check passes on the correct core, so
the three runs of a check stay in one job. The number of shares comes from the job matrix and not from a
second constant, so adding or removing a share cannot leave checks out in silence.

---

## D-057: Random programs from a fixed list, plus new seeds in every full run

**Decision.** `tb/random/seeds.txt` lists 270 programs: 45 seeds for each of the six profiles, a third with
each kind of memory delays. The committed report, the checkpoint and the coverage use only this list. The
`full` workflow also runs 90 seeds that depend on its run number. A new seed that fails is added to the list.
The minimum of 1 million instructions per profile and 10 million in total counts only instructions of the
fixed list that retired and were compared with Spike.

**Alternatives.** New seeds in every run and no list; a fixed list only; counting packets, which include
traps.

**Reason.** A report can be made again and compared only if the seeds are fixed. A fixed list alone would
stop finding errors after its first pass. The run number gives new seeds without a random choice that
would be lost with the log, and repeating a CI run repeats its seeds. A trap-heavy program has many
packets for few completed instructions, so traps are counted apart.

The generator writes no expected results, because Spike runs in lockstep. It knows the ISA manual and the
memory map, not the RTL.

---

## D-058: Functional coverage in a separate build, counted twice

**Decision.** The coverage bins are SystemVerilog covergroups in `tb/cov`, bound to the simulation top and to
the core. They are compiled only into their own harness build. The 1348 bins that the RVFI port shows are
counted a second time by `tb/cov/trace_count.py` from the text of the RVFI trace, and
`scripts/coverage.py` requires equal counts for every run. The two counters have separate decoders.

**Alternatives.** Counting in the C++ harness; coverage in every build; one implementation of the bins.

**Reason.** Bins inside the core need its internal signals, which a bound module can read without
changing the RTL. An error in a coverage model usually shows as a bin that is hit too easily, and nothing
else in the environment would notice it. The second count finds such an error. The trace does not have the
signals of the 132 bins inside the core. For 55 of them another source still knows the number, or the sum
of a few bins: the memory models count requests, stalled cycles and cycles by requests in flight, and the trace
shows traps by cause, redirects and the high halves of the counters. `tb/cov/second_count.py` compares these
22 sums. For the other 77 (forwarding paths, reasons to wait, the other stages at a trap, dropped
responses) no independent source exists, and the directed programs, whose
counts are in a column of their own, are the only cross-check. The separate build keeps the sweep fast.

---

## D-059: The random programs alone must reach the coverage goals

**Decision.** A bin counts as covered only if a random program hits it. The directed programs run too, but
have their own column. 90 programs of the fixed list (the first five seeds of each line) are measured. An
excluded bin that is hit is an error.

**Alternatives.** One sum over all programs; coverage of the complete list.

**Reason.** With one sum, a directed program written for a case would hide that the generator never
produces it. The first 90 programs hit every bin that can be hit, and measuring more would not change
the result, only the time. An exclusion is a claim about the core, so the check must be able to
disprove it.

The generator deals the pairs of a CSR instruction and a CSR from one mixed list, and each seed goes on where the
seed before it ends. Independent random choices left some of the 642 pairs with a single place in the 90
programs, so an unlucky change of the generator could have lost their bins.

---

## D-060: The compliance configuration describes the core, except where the framework needs a device in Sail

**Decision.** `tb/act4/config` has one description of the core for the framework (extensions and
parameters) and one for Sail. The Sail file lists every setting of version 0.16. Sail gets a CLINT and an
interrupt generator that the core does not have, because the framework refuses to build any test without
them. The macros that end a test or print write the high word of `tohost` first.

**Alternatives.** Starting from the framework's own Spike configuration; a file with only the differences
from Sail's defaults; an own copy of the framework without the device check.

**Reason.** The framework selects tests from this description, so a wrong entry removes tests without an
error. A short file of differences would hide what Sail's defaults decide. The two devices lie outside the
core's memory map. Only the framework's startup code uses one of them: in the run on Sail it sets the timer so
that it never raises an interrupt. What the tests do with a timer or a software interrupt is switched off for
a core without them. The framework's own macros write the low word of `tohost` first. The harness acts on that
word (spec section 6), and would act before the high word is there.

---

## D-061: The compliance tests are built with the compiler of the Ubuntu package

**Decision.** The framework accepts GCC 15 or later. `scripts/act4_framework.py` lowers this limit to 14 and
changes nothing else. CI builds the tests on Ubuntu 26.04, which has the same compiler package as the
development machine, and runs them on Ubuntu 24.04 like everything else. The tests are cached under a key
made of the configuration and of the scripts that hold the pinned versions.

**Alternatives.** Building GCC 15 from source; a binary release of another toolchain; building the tests on
Ubuntu 24.04.

**Reason.** The limit says what the framework's authors test. The selected tests are assembly files, so the
compiler only calls the assembler and the linker. A second toolchain would be a new dependency for no known
gain. The assembler of Ubuntu 24.04 (2.42) has no `-march=help`, which the framework calls before it builds a
test. A build in empty folders gave the same 85 programs, byte for byte in everything that is loaded.

---

## D-062: The list of compliance tests also names what is not tested

**Decision.** `tb/act4/tests.txt` has every test of the selected suites: those that run, those that run but
compare nothing on this core, and those that need a missing extension, with its name. The run fails on any
difference from what was built. The report counts for each test the values compared with Sail, and how many of
them are not zero.

**Alternatives.** Comparing only the number of tests; listing only the tests that run.

**Reason.** "All tests pass" says little if a change of the configuration can leave tests out, or if a test
does nothing on this core. Seven tests are built although their whole body is switched off without supervisor
mode. Marking them, and measuring that the mark is right, keeps them from being taken for evidence. When
Phase 10 adds that mode, the marks no longer fit and the run fails until the list is corrected.

---

## D-063: The mutation report runs named tests, and checks its excuses

**Decision.** Each mutant is listed with a named test, how the run must end and the message it must show. The
report runs each of these tests on the correct core as well. A mutant without a test needs either a reason why
the gap is accepted or an argument why nothing can tell it from the core. Then every directed program, every
riscv-test that applies and one random program of each profile run on it with all three kinds of memory delays,
and all must pass. The mutants that ran in every push still do; the others run only in the full workflow.

**Alternatives.** Generating mutants automatically; counting a mutant as found when any test fails; running
every test on every mutant; one list for both workflows.

**Reason.** A generated mutant has no expected test, and most of the work would go into sorting out those that
change nothing. "Any test fails" hides that the test meant for an error does not find it. A run that must end in
one way, with one message, also shows that the error is found for the right reason. An argument that a mutant
changes nothing is easy to get wrong, so programs try to disprove it, and so does the unit test of the block,
which reaches states that the core never makes. They cannot prove it, which is why the argument is in the report.
What an argument takes from the source is checked as well where that is possible: an assertion requires that EX and
MEM never redirect fetch together, and a test looks up every use of the redirect target in the fetch unit.

A mutant may hang the core, and is then found by the cycle limit. The limit of 110 s on the wall clock must not end
such a run first. It takes 15 s with two jobs on the development machine, so another machine can be 7 times slower.

Two mutants showed missing tests. A load into `x0` that stalled the next instruction changed only a counter
that no program checked, and `hpm_counters` now does. A divide that starts behind a multiply is wrong only if
the first result waits for longer than a divide takes. The core never lets that happen, but the unit test of
the block now does.

---

## D-064: Line coverage puts the programs and the unit tests together by source line

**Decision.** The harness has one more build with Verilator's line and toggle coverage, for the programs of the
functional coverage report. The unit tests have a mode that builds the blocks with the same options. Both are
put together by file, line, column and kind of point. An uncovered point needs an explanation, which is found
by the text of its line, and an explanation that fits no uncovered point is an error. Tests with a deliberate
error in the RTL are not measured.

**Alternatives.** Merging with `verilator_coverage`; explanations by line number; switching the measurement
off around lines with comments in the RTL; only the programs, or only the unit tests.

**Reason.** `verilator_coverage` keeps a block in the core apart from the same block in its unit test, because
their hierarchies differ. A line number goes stale with every edit above it. Comments that switch coverage off
would hide the line from the report. Some lines only run in a unit test: the second multiply/divide model
for the formal checks is not in the core that the programs run on.

Verilator counts an item of a `case` behind its last statement. If that is a `return`, the count stays 0
although the line runs. A test shows this with a small module, so a later version of Verilator that counts these
items makes the test fail. This affects eight lines of the decoder. The explanation names the functional bins that
are only hit if the line runs, and those bins must be hit. Rewriting the function without `return` would only
serve the tool, and would make every proof and report of the core out of date.

---

## D-065: The waveform target has its own small simulation program

**Decision.** `make -C tb/wave` builds the core with FST tracing and a simulation program of its own. It uses the
harness's memory model, program loader and exit handling, but not Spike. A module bound to the core finds the
first forwarding event and the first load-use stall and reports them, and the program prints the time windows.
Neither CI nor a checkpoint runs the target.

**Alternatives.** Tracing as an option of the harness; time windows written down by hand; a script that searches
the finished file.

**Reason.** The reports name the git tree of `tb/harness`, so an option there would make five of them out of date
for a picture. Windows found from the signals stay right when a program changes. A search in the finished file
needs a converter that the tool setup does not install. The forwarding event is one in which the register file,
WB and MEM hold three different values of the register, because it shows that the newest one wins.

---

## D-066: Benchmark sources come from submodules and are not changed

**Decision.** CoreMark v1.02 and Embench 1.0 are submodules, and Dhrystone is the copy in riscv-tests. Only the few
functions that a suite needs from its environment are ours (`sw/benchmarks`). They share one startup file, one
console and one piece of code that reads the counters. `main()` keeps its name.

**Alternatives.** Copies of the sources in this repository; Embench 2.0; another Dhrystone.

**Reason.** A score means something only if the measured code is the code that others measure. CoreMark checks this
itself with checksums, and its name may not be used for changed sources. Embench has a license (GPL version 3) that
does not mix with this repository's files. Embench 2.0 exists only as release candidates. `main()` is not renamed
because GCC treats a function of that name in a special way, and Dhrystone's measured loop is in it. With this compiler
a renamed `main()` gave the same number of cycles, so this is only a precaution.

---

## D-067: One set of flags for every core, and the C library's release build

**Decision.** Everything is compiled with `-O2`. CoreMark is measured once more with `-O3 -funroll-loops`. The programs
are linked with the release build of picolibc. The report names all three.

**Alternatives.** Only the flags with the best score; the default build of picolibc; string functions of our own.

**Reason.** Later cores are compared with this one, which needs flags that do not change. The second CoreMark is close
to what most published scores use. The library matters more than expected: its default build is compiled for size, and
its `strcmp()` and `memset()` work byte by byte. The first makes Dhrystone clearly slower, the second `statemate` in
Embench. The speed of the core is measured here, so the library built for speed is the right one, but a score without
the name of its library cannot be compared.

---

## D-068: Scores come from the run in lockstep, except the long runs of CoreMark

**Decision.** Every program runs in lockstep with Spike with a memory that answers in one cycle, and this run gives its
score. A second run without Spike uses the random delays. CoreMark requires at least 10 seconds, so it also runs for
more than 500 million cycles without Spike, with each of its two sets of seeds. The clock of 40 MHz that turns cycles
into seconds is that of the FPGA build (D-070). An iteration of the long run must take as many cycles as one of the short run, within
0.2%.

**Alternatives.** The long runs in lockstep; only short runs; a lower assumed clock, for which a short run would last 10
seconds.

**Reason.** The number that is reported should come from a run in which every instruction was checked. That is not
practical for the long runs, because Spike makes a run much slower, so the comparison of the iterations connects
them with a checked run. A clock chosen to make the run short would follow the rule only in its wording.

---

## D-069: The counters are checked before a score is believed

**Decision.** At the end of each run the program prints `mcycle` and `minstret`, and the runner compares them with the
cycles and instructions that the simulator counted. The difference must be small, and with the one-cycle memory it may
vary by at most 2 between the programs, because the linker shortens some address calculations. With that memory the
retired instructions and the four kinds of stall cycles must also add up to the cycles.

**Alternatives.** Trusting the counter tests of Phase 2; a monitor in the simulation that records each read.

**Reason.** Every score is a counter value, and lockstep cannot check `mcycle`, because Spike gets it from the core. The
programs differ a lot in length, and a difference that is nearly the same for all of them shows that the counter neither
misses nor adds cycles. Two cores with a deliberate counter error pass in lockstep and are found by
these checks. The sum does not hold with slower memory: an empty place in the pipeline can close up behind an
instruction that waits for data, so its cycle counts as a stall although it costs nothing in the end.

---

## D-070: The FPGA system runs at 40 MHz

**Decision.** The system for the DE10-Lite gets a 40 MHz clock from a PLL. The core does not change. The numbers come
from a trial compile of the core with registers on its ports, and with 128 KiB of block RAM behind them
(`scripts/fpga_core_trial.py`, `reports/fpga_core_trial.txt`).

**Alternatives.** 50 MHz without a PLL; 45 MHz; a change of the core for speed; a RAM with a register at its output,
which answers after two cycles.

**Reason.** With registers on its ports the core meets 50 MHz, but not with block RAM: it misses by 3.0 ns, and by 1.5 ns
with the setting of the tool that does most for speed. The output of the RAM and the multiplexer behind its 128
blocks take about 5 ns, a quarter of the cycle. The rest of the system can only make this worse. At 40 MHz there are
1.9 ns left with the default settings. 45 MHz would leave about 0.7 ns, and only with the special setting.

The slowest path goes from the fetched instruction through the decoder and the load-use check into a 64-bit performance
counter. A register in front of the counters would remove it, but the next path misses 50 MHz too: load data through
alignment, forwarding and the ALU to the address checks. So one small change is not enough, and any change means that
the core has to be verified again. The slower RAM would cost a cycle for each fetch after a jump and each
load. Scores per MHz do not depend on the clock.

---

## D-071: The FPGA system answers in one cycle and has only what the benchmarks need

**Decision.** The system for the DE10-Lite has 128 KiB of block RAM, a UART that only sends, and one register for the
display and the LEDs (spec sections 2.1 to 2.7). Every unit answers in the cycle after the request. The two
I/O units share one entry of the region table. `KEY0` resets the core but does not reload the RAM, so the startup code
restores `.data` from a second copy.

**Alternatives.** The SDRAM of the board; a complete 16550 now; the vendor's UART over the programming cable; a
register layout of our own for the UART; one region for each unit; a RAM that is loaded again by a small boot program.

**Reason.** The benchmarks fit in block RAM, and a RAM that answers in one cycle gives the same cycle count as the
simulation, so a run on the board can be compared with it exactly. SDRAM would need a controller with its own
verification, and the caches that would hide its delay come in Milestone 3. The UART has the register addresses of a
16550 because the driver, OpenSBI and Linux expect them later; the vendor's UART would tie the system to one FPGA.
One region for both I/O units keeps the address check in EX small, which is on one of the slowest paths of the
core. A boot program would need a second memory and a protocol to load it. Copying a few bytes of
`.data` does the same for programs that do not change their own code.

---

## D-072: The on-chip RAM is written in the form that Quartus maps to block RAM

**Decision.** `soc_ram` has one line for the write of each byte, and both ports read in every cycle, also without a
request. `check_rtl.py` checks the modules with this RAM in Yosys with 256 bytes, and the lint uses the full size.

**Alternatives.** The vendor's RAM block instead of an array; a loop over the bytes; reads only with a request; a
model of the RAM for Yosys.

**Reason.** An array keeps the RAM the same in simulation and on every FPGA. Quartus recognizes a dual-port RAM only in
certain forms. With a loop it made registers, and with an enable on the reads two copies of the RAM, which do not
fit in this FPGA. An extra read changes nothing that the core can see, because the response has its own
valid bit. The Yosys check turns the RAM into registers, which does not end for 128 KiB, and its result does not depend
on the size.

---

## D-073: The system on chip is compared with the harness, not only with Spike

**Decision.** `tb/soc` runs `soc_top` with the parameters of the FPGA build. Spike runs in lockstep as on the harness;
a load from the I/O region gives Spike the data of the core (rule S4). The testbench decodes the serial output, and
compares each byte and the board outputs with what the program wrote. Every benchmark must print the text of its run on
the harness, with the same cycles, instructions and stall cycles in the timed part.

**Alternatives.** Only the text at the end; a run without Spike; trusting the unit tests of the UART and the RAM.

**Reason.** The run on the board will be compared with this simulation, so the simulation itself has to be connected
with the runs that gave the scores. The code of the timed part is the same in both builds only if the linker shortens
the same instructions, which depends on the distance of the variables from `gp`. Both linker scripts therefore align
`.data` and `.bss` to 64 bytes. That also changed the Embench programs a little, because more variables are now in
reach of `gp`: `statemate` is 5.5% faster, all others change by less than 0.1%. Writes to the UART have no effect that
Spike could check, which is why the receiver looks only at the pin.

---

## D-074: The FPGA build has a fixed program, and its report fails on anything unexplained

**Decision.** The build for the DE10-Lite has the long CoreMark run in its RAM. `scripts/fpga_build.py` makes the report
and ends with an error if there is a negative slack in any corner, a path without a constraint, a warning without an
explanation in the script, a pin at another place than in `fpga/de10lite/pins.tcl`, another read-during-write mode of the
RAM than spec section 2.3 needs, or a word in the RAM that is not that of the program. CI cannot run Quartus, so the
checkpoint checks that the report belongs to the current sources.

**Alternatives.** A boot program that loads the RAM over a serial line; reading the reports of the tool by hand.

**Reason.** One file for the board that contains the program needs no second tool and no protocol. The program is part of the
report's sources, so the file for the board can be named by its checksum. Reports of the tool are long, and a new
warning in them is easy to miss.

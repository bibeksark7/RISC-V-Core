# Verification plan

This plan lists every feature of the specification ([spec.md](spec.md)), the tests and checks
that cover it, how coverage is measured, and its status. A feature is only marked done when its
check has been run and has been seen to fail on a deliberately broken design or input.

Status values: **planned**, **in progress**, **done**, **gap** (documented, with reason).

---

## 1. Principles

- **Lockstep co-simulation is the main check.** Every retired instruction is compared with Spike
  (spec section 11). Directed and random tests mostly provide stimulus; co-simulation decides
  pass or fail.
- **No hard-coded latencies.** Tests check behavior through retirement (RVFI) and handshakes,
  never by counting cycles, so the same tests run unchanged on the in-order and out-of-order
  cores.
- **Every checker is tested.** Each checker gets a negative test: an injected mismatch, a mutant
  or a planted bad input that it must catch.
- **Reproducible.** Random tests log their seed and replay from it. Every report records the git
  tree hash of the RTL it ran on, and a checkpoint fails if a report is stale.
- **Sync is visible.** Every value copied from the core into Spike is logged with its rule
  (spec 11.3), and run summaries count them.

## 2. Verification layers

| Layer | Tool | Runs in |
|---|---|---|
| Lint and synthesizability | `verilator --lint-only -Wall` and Yosys on every module, also in the configurations of `rtl/configurations.txt` (`scripts/check_rtl.py`) | fast CI |
| Block unit tests | cocotb + pytest, Python reference models, constrained-random stimulus | fast CI |
| ISA tests | riscv-tests (`rv32ui`, `rv32um`, and the machine-mode `rv32mi` tests; M4: `rv32ua`, `rv32si`, and the `rv32mi` tests that need M4 features) in co-simulation | fast CI |
| Compliance | riscv-arch-test through ACT4, Sail 0.16 reference, in co-simulation | nightly, checkpoint |
| Co-simulation | Verilator harness + Spike, every packet compared | fast CI (short), nightly (long) |
| Random programs | in-house generator, written from the ISA manual | fast CI (a sample), nightly (the fixed list and new seeds), checkpoint |
| Formal | riscv-formal (core), SymbiYosys (block invariants) | nightly |
| Assertions | SVA bound to blocks, run in Verilator | every simulation |
| Coverage | functional coverage in a separate harness build, Verilator line and toggle coverage | nightly, checkpoint |
| Mutation | patch-based RTL mutants, each killed by a named test | checkpoint |
| Benchmarks | CoreMark, Dhrystone, Embench-IoT in co-simulation and on FPGA | nightly (simulation) |

## 3. Plan

### 3.1 Harness and checker infrastructure (Phase 1)

| ID | Feature | Method | Pass criterion / coverage | Phase | Status |
|---|---|---|---|---|---|
| INF-1 | ELF loader | load riscv-tests and project ELFs into the memory model | segments, entry point and `tohost`/`fromhost` found; missing symbols rejected | 1 | done |
| INF-2 | Memory model | unit tests of the valid/ready protocol (spec 3.3) with random ready and response delays | in-order responses, one per request, no loss | 1 | done |
| INF-3 | HTIF exit and `write` | on Spike: the hello-world (pass and exit code 3). On the harness: the stub program (`write` syscall, then exit 0 or exit code 3), and variants with a device command, an unsupported syscall and a write length that wraps past 2^64 | exit codes reported; console output printed; every unsupported command is fatal | 0 (Spike), 1 (harness, stub core) | done |
| INF-4 | RVFI trace | decode and print packets from a stub core, with `NRET` = 1 and 2 | fields match the stub's known sequence; 2-channel packets are processed channel 0 first | 1 | done |
| INF-5 | Lockstep checker | stub core replaying the co-simulation test program, checked against Spike in lockstep, then with injected errors in each compared field (PC, insn, next PC, trap set and cleared, rd, rd value, rs1 and rs2 values, also for `x0`, mem addr/data/masks), and in each CSR rule of spec 10.2 (wrong `rdata` and missing `rmask` under R1 and R2, wrong or legalized `wdata` and wrong `wmask` under W1, wrong trap entry and MRET values and a missing `wmask` under W2, a `wmask` set by a counter increment under W3), plus a synced load the core does not report (S4) | every injected error stops the run at the injected packet with both traces printed | 1 | done |
| INF-6 | Sync rules S1-S8 | one directed case per rule; for S1 a plain read of `mcycle` and of `mcycleh`, a write, and `csrrs` on `mcycle` with a nonzero `rs1` (read-modify-write), and reads of `mcycleh` where the core's high half differs from Spike's; plus a case where a sync is *not* allowed (a `minstret` difference); each rule disabled in turn | each override logged with its rule; under S1 Spike's read value, read-modify-write result and written value match the core's with no other override; the non-allowed difference is a mismatch; with a rule disabled the run stops where the rule is needed | 1 (S1-S4, S6), 10 (S5, S7, S8) | done for S1-S4, S6 |
| INF-7 | Spike configuration | start state, RAM size, no device tree, boot ROM, debug module or CLINT (spec 11.1) | first packet matches; `mip` reads 0 on Spike; loads from `0x0` (debug module), `0x1000` (boot ROM), `0x0200_0000` (CLINT) and the first address past RAM fault on Spike. A run with a larger `--ram-bytes` shows Spike's RAM follows the harness's | 1 | done |
| INF-8 | Timeout | program that never exits | run fails at the cycle limit | 1 | done |
| INF-9 | RAM size matches the core | a harness built for a core with a fixed RAM size, run with the same and with another `--ram-bytes` (spec 11.5) | the same size runs; any other is rejected with status 3 before the run starts | 2 | done |
| INF-10 | End of the run | stub core that retires each store after writing it, as the in-order core does: a normal run, a run with an error injected into the exit store's packet, and a run where that packet never appears (spec 6) | every packet up to the exit store is compared; the injected error is a mismatch at that packet; the missing packet is a harness error | 2 | done |
| INF-11 | Assertion failure | runs in which an assertion fails (SVA-1, SVA-2) | the run ends with status 5, not with the status of a failing program, and prints the last packets (spec 11.5) | 2 | done |

INF-1 to INF-4 and INF-8 run on the stub core (decision D-025): `tb/harness/test_mem_port` for
INF-2 and `tb/harness/tests/test_harness.py` for the rest, both from `make -C tb/harness test`.
Each check was also seen to fail: invalid ELF files, deliberate memory model faults and protocol
violations, broken RVFI streams (`+stub_fault=`), unsupported HTIF commands and a program
without an exit. The project hello-world runs on the in-order core (`test_core.py`), with exit code 0
and with exit code 3.

INF-5 to INF-7 run on the stub core with the co-simulation test program
(`tb/harness/stub/cosim_prog.S`): `tb/harness/tests/test_cosim.py`, from the same `make` target.
Every run of the stub programs in INF-3 and INF-4 is also checked against Spike. The INF-5
results (field, injected packet, packet where the run stopped) are written to
`build/harness/cosim_injections.txt`, and the phase 1 checkpoint requires every row to pass. The
checker was also seen to fail its tests when broken on purpose: with the W3 `wmask` comparison,
the `mem_rdata` comparison, rule S1 or trap detection removed.
The high-half case of rule S1 has its own program (`tb/harness/stub/mcycleh_prog.S`), because the
core's `mcycle` must cross a multiple of 2^32 before Spike's does. It was seen to fail with rule S1
changed to set only the low 32 bits; no other test did.

### 3.2 ISA (M1 on, every core)

| ID | Feature | Method | Pass criterion / coverage | Phase | Status |
|---|---|---|---|---|---|
| ISA-1 | RV32I | riscv-tests `rv32ui-p-*` except `ma_data` (below) | all pass in co-simulation | 2 | done |
| ISA-2 | M extension | riscv-tests `rv32um-p-*`; division corner cases (divide by zero, overflow) | all pass; corner cases covered | 2 | done (`sw/directed/div_corners.S`) |
| ISA-3 | Zicsr | riscv-tests `rv32mi-p-csr` and `rv32mi-p-mcsr`, CSR-1 | all pass | 2 | done |
| ISA-4 | Zifencei | riscv-tests `rv32ui-p-fence_i`, self-modifying-code directed test | stores are fetched after FENCE.I | 2 | done (`sw/directed/fence_i.S`) |
| ISA-5 | Every opcode | functional coverage bin per instruction | 100% of implemented instructions retired in co-simulation | 3 | done (`insn.retired` in `reports/coverage_inorder.txt`; ECALL and EBREAK never retire and count when they trap) |
| ISA-6 | Machine-mode behavior | riscv-tests `rv32mi-p-*` that apply to M-mode only (table below) | all applicable tests pass in co-simulation | 2 | done |

One `rv32ui-p` test does not apply. `ma_data` checks that misaligned loads and stores return the
right data without a trap, but this core raises an exception for them (spec section 1). It fails
on Spike in the configuration of spec 11.1 for the same reason. Misaligned accesses are covered by
the `rv32mi` tests `ma_addr` and `*-misaligned` and by TRAP-1. The other 41 `rv32ui-p` tests and all
8 `rv32um-p` tests apply. `sw/riscv-tests/tests.txt` lists every test of the three suites with whether
it applies; `scripts/riscv_tests_on_spike.py` checks the list and runs every test on Spike alone
(results in `reports/riscv_tests_spike.txt`).

`scripts/core_programs.py` runs every test that applies and every directed program (`sw/directed`) on
the core in lockstep, in each delay profile and with several seeds. The seed also sets the random values
that the core's registers hold before reset. The results are in `reports/core_programs.txt`.
`tb/harness/tests/test_core.py` runs this script and hello-world, checks from the traces that the
directed programs cover what the rows below ask for, and then runs mutants of the core
(`tb/harness/tests/mutants.py`), each of which a named assertion or program must catch. The mutation
report of section 3.11 has these mutants and more.

The `rv32mi-p` tests in the pinned riscv-tests, and which ones apply from Phase 2:

| Test | Runs from | What it checks on this core |
|---|---|---|
| `breakpoint` | Phase 2 | the core has no triggers (spec 4): `tcontrol` raises illegal instruction (the test catches it), `tselect` and `tdata1` read 0 after writes, so the test takes its "breakpoint type not supported" path. Breakpoint matching itself is not tested, because triggers are not implemented |
| `csr` | Phase 2 | CSRRW/S/C and immediate forms on `mscratch`; the user-mode and F-extension parts are skipped by the test itself, because `misa` shows neither |
| `mcsr` | Phase 2 | `misa` MXL, `mhartid` = 0, identification CSRs readable, `mtvec` and `mepc` writable |
| `illegal` | Phase 2 | an illegal instruction traps with the right cause; the supervisor parts are skipped by the test, because `mstatus.MPP` cannot hold S |
| `ma_fetch` | Phase 2 | jumps and taken branches to a misaligned target trap (cause 0); the parts that need the C extension are skipped, because `misa.C` cannot be set |
| `ma_addr` | Phase 2 | misaligned loads and stores of each size trap with the right cause and `mtval` |
| `scall` | Phase 2 | ECALL from M-mode (cause 11) |
| `sbreak` | Phase 2 | EBREAK (cause 3) |
| `shamt` | Phase 2 | a shift with `shamt[5]` set is an illegal instruction on RV32 |
| `lh-misaligned`, `lw-misaligned` | Phase 2 | misaligned loads trap; the handler checks the cause and emulates the load |
| `sh-misaligned`, `sw-misaligned` | Phase 2 | misaligned stores trap; the handler checks the cause and skips the store |
| `instret_overflow` | Phase 2 | writes to `minstret`/`minstreth` and the carry into `minstreth` (`mcountinhibit` is read-only zero, which the test allows) |
| `zicntr` | not applicable | needs Zicntr (`cycle`, `instret` and their high halves), which M1 to M3 do not implement (spec 1); these addresses raise illegal instruction, so the test fails at its first case by design |
| `pmpaddr` | not applicable | needs PMP, which M1 to M3 do not implement (spec 1, zero PMP regions); `pmpcfg0` raises illegal instruction, so the test fails by design |

### 3.3 Traps (spec 1.1)

| ID | Feature | Method | Pass criterion / coverage | Phase | Status |
|---|---|---|---|---|---|
| TRAP-1 | Each exception cause 0, 1, 2, 3, 4, 5, 6, 7, 11 | directed test per cause and per access size; illegal words of every encoding length (low bits `00`, `01`, `10`, 32-bit, and longer prefixes) | `mcause`, `mepc`, `mtval`, `mstatus` match Spike | 2 | done (`sw/directed/trap_causes.S`) |
| TRAP-2 | Priority | instructions with two possible exceptions (misaligned and out-of-region access) | the higher-priority cause is taken | 2 | done (`sw/directed/trap_causes.S`) |
| TRAP-3 | Precision | exceptions behind every kind of older and younger instruction (in-order: in each stage; out-of-order: with full queues, during a mispredict) | no side effect from the trapping or any younger instruction | 2, 5 | in progress: in-order core done (`sw/directed/trap_precision.S`); out-of-order core in Phase 5 |
| TRAP-4 | MRET | return paths with MIE/MPIE combinations | state matches Spike | 2 | done (`sw/directed/trap_return.S`) |
| TRAP-5 | Interrupts | CLINT timer, software, PLIC external; taken at every pipeline state | rule S8 used; `mcause`/`mepc` match | 10 | planned |

### 3.4 CSRs and counters (spec 4, 5)

| ID | Feature | Method | Pass criterion / coverage | Phase | Status |
|---|---|---|---|---|---|
| CSR-1 | CSR map sweep | read all 4096 addresses; write all-ones, zero and seeded random patterns to each existing CSR and read back (random patterns reveal WARL legalization that two fixed patterns can miss) | trap/no-trap and every read value match Spike, with only rules S1-S3 and S6 used. Reads of synced addresses (`mcycle`(`h`), implemented `mhpmcounter`(`h`) and `mhpmevent`, `marchid`) are copied from the core, so co-simulation does not check their values: CNT-2, CNT-3 and CSR-2 check them with self-checking programs | 2 | done (`sw/directed/csr_sweep.S`) |
| CSR-2 | Reset values | self-checking program: read every CSR before any trap and compare with spec 4 in software, failing through `tohost` | every value matches spec 4, including the synced addresses | 2 | done (`sw/directed/csr_reset.S`, with registers that start at random values) |
| CNT-1 | `minstret` | compared on every read; trapping instructions not counted; write then read; a write just below a carry into `minstreth` | matches Spike with no sync | 2 | done (`sw/directed/counters.S`) |
| CNT-2 | `mcycle` | self-checking program (compares in software, fails through `tohost`): successive reads; write `mcycle` and `mcycleh` and read back; write a value just below a carry and read with the high-low-high loop | reads increase; a read-back is at least the written value and below it plus a loose bound (2^16, a sanity limit, not a latency); `mcycleh` increments at the carry; the high-low-high loop returns a consistent 64-bit value | 2 | done (`sw/directed/counters.S`) |
| CNT-3 | Custom counters | self-checking programs (compare in software, fail through `tohost`): write then read back every implemented `mhpmcounterN` and `mhpmcounterNh`; read every `mhpmeventN`; cause each event and read the counters and `mcycle` before and after | a read-back is at least the written value and below it plus a loose bound; each `mhpmeventN` reads its event ID (0 when not implemented). Flush counters (`mhpmcounter7`, `8`): the difference equals the known number of events. Stall counters (`mhpmcounter3` to `6`), whose values depend on memory delays: the count rises over a section that causes the stall, in a delay profile where it occurs; the load-use and multiply/divide counts do not change over a section without those instructions; the four differences together never exceed the `mcycle` difference | 2, 5 | in progress: the six M1 events done (`sw/directed/hpm_counters.S`); M2 events in Phase 5 |

### 3.5 Memory interface (spec 3.3)

| ID | Feature | Method | Pass criterion / coverage | Phase | Status |
|---|---|---|---|---|---|
| MEM-1 | Protocol | SVA on both ports (stable request while not ready, outstanding limit, one response per request) | no assertion failure in any run | 2 | done (`tb/sva/fetch_sva.sv`, `tb/sva/dmem_sva.sv`). Each part was seen to fail on each port: the stable request and the limit on mutants, a response without a request on the assertions alone (`tb/unit/port_sva`) |
| MEM-2 | Back-pressure | random ready and response delays in every co-simulation run | all tests still pass; delay bins covered | 2 | done (`build/harness/port_stats.txt`) |
| MEM-3 | PMA | accesses at region boundaries and outside every region | access fault raised before the access; no bus request issued | 2 | done (`sw/directed/pma_bounds.S`) |

### 3.6 Assertions

SVA bound to the core and its blocks, checked in every simulation. Block-level assertions (queue
pointers, handshakes) are added with each block and listed in its unit-test row.

| ID | Property | Spec | Pass criterion | Phase | Status |
|---|---|---|---|---|---|
| SVA-1 | Interrupt inputs stay 0 before M4 | 3.2 | no failure in any run; fires for each line driven with `--drive-irq` | 2 | done |
| SVA-2 | RVFI channel rules: valid channels contiguous from channel 0, `rvfi_order` increases by one across channels and cycles, a trap packet is the youngest valid channel, a serializing instruction retires alone | 10.2 | no failure in any run; each part fires on a stub that breaks it | 1 (stub), 2, 6 | in progress: no failure on the in-order core; two channels on a core in Phase 6 |
| SVA-3 | Disabled RVFI port is constant zero | 10.2 | holds in an `RVFI_EN` = 0 build; fires when one output bit is not 0 | 2 | done |
| SVA-4 | A discarded memory response (fetch response after a redirect, load response after a squash) changes no state: no register write, no wakeup, no fetch-queue entry, no RVFI packet | 3.3 | no failure in any run; fires on mutant MUT-13 | 2 (fetch), 5 (load) | in progress: fetch side done on the core. The in-order core never squashes a load after its request, and an assertion checks that (`tb/sva/inorder_sva.sv`); load side in Phase 5 |
| SVA-5 | In-order pipeline control: FENCE.I leaves MEM only when every data request has been answered; at most one stall counter counts in a cycle, and exactly one in every cycle in which no instruction moves from ID to EX; EX and MEM never redirect fetch in the same cycle | 5.2, 7.6 | no failure in any run; each fires on a mutant | 2 | done (`tb/sva/inorder_sva.sv`) |

### 3.7 In-order pipeline (spec 7)

| ID | Feature | Method | Pass criterion / coverage | Phase | Status |
|---|---|---|---|---|---|
| PIPE-1 | Forwarding paths | random hazard-heavy programs | every path (MEM to EX, WB to EX, each operand) covered | 2, 3 | done (`sw/directed/hazards.S`; bins `forward.*` and `kept.*` in `reports/coverage_inorder.txt`) |
| PIPE-2 | Load-use stall | directed and random | stall bin covered; results correct | 2, 3 | done (`sw/directed/hazards.S`, `sw/directed/hpm_counters.S`; bins `wait.load_use.*`) |
| PIPE-3 | Branch and jump flush | random branch-heavy programs | taken/not-taken per branch type covered | 2, 3 | done (`sw/directed/branches.S`; bins `control.*` and `discard.*`) |
| PIPE-4 | Mul/div stall with hazards | random programs mixing M and dependent ALU ops | covered and correct | 2, 3 | done (`sw/directed/hazards.S`; bins `wait.mul_busy.*`, `wait.div_busy.*` and `forward.*.muldiv`) |
| PIPE-5 | CSR restart | CSR instructions followed by dependent instructions | correct values; restart counted | 2 | done (`sw/directed/csr_restart.S`; the count in `sw/directed/hpm_counters.S`) |
| PIPE-6 | Decoder | cocotb test against a Python decode table: every opcode, `funct3` and `funct7` combination, plus random 32-bit words; the table and the Python instruction model are checked against Spike on 40000 random instructions | legal/illegal and decoded fields match the table | 2 | done (`tb/unit/decoder`) |
| PIPE-7 | ALU and branch compare | cocotb test with a Python model, random and corner operands (0, -1, min, max, shift amounts 0 and 31) | model match | 2 | done (`tb/unit/alu`) |
| PIPE-8 | Multiply/divide unit | cocotb test with a Python model, random and corner operands (divide by zero, `-2^31 / -1`), random issue timing, multiplies started in consecutive cycles, flushes at random times; once more with `RISCV_FORMAL_ALTOPS` | model match in both modes; result handshake never lost | 2 | done (`tb/unit/muldiv`) |
| PIPE-9 | CSR file | cocotb test: reset values, write masks, read-only and illegal addresses against the table in spec 4, trap entry, MRET and counters in random cycles; the table is checked against `reports/spike_csr_map.txt` | model match on every output | 2 | done (`tb/unit/csr_file`) |
| PIPE-10 | Register file | cocotb test: random reads and writes, write-before-read in the same cycle, `x0` | model match; `x0` always reads 0 | 2 | done (`tb/unit/regfile`) |
| PIPE-11 | Fetch unit and PMA check | cocotb test with random memory, decode and redirects, and directed redirects: while a request is stalled, with 1 and 2 requests in flight, a second redirect before the first target is requested; a full buffer; fetch faults | program order from each target with the right data; each kind of redirect seen more than 20 times in the random test; MEM-1 (fetch side) and SVA-4 hold | 2 | done (`tb/unit/fetch_unit`, `tb/unit/pma_check`) |
| PIPE-12 | Store and load alignment | cocotb test against a byte memory: every size and offset, signed and unsigned, random data | model match | 2 | done (`tb/unit/mem_align`) |

### 3.8 Out-of-order core (spec 8)

| ID | Feature | Method | Pass criterion / coverage | Phase | Status |
|---|---|---|---|---|---|
| OOO-1 | Free list | cocotb unit test with a Python model; SBY invariants (spec 12.3) | model match; proofs pass | 5 | planned |
| OOO-2 | RAT and checkpoints | unit test; SBY restore property; checkpoint content after the branch's own rename (JALR with `rd`, branch in slot 0 and in slot 1 of a group) | model match; proof passes | 5 | planned |
| OOO-3 | ROB | unit test; SBY in-order commit and occupancy | model match; proofs pass | 5 | planned |
| OOO-4 | Issue queues, wakeup/select | unit test with random readiness; SBY never-select-not-ready; back-to-back ALU coverage | model match; proof passes; back-to-back bin covered | 5 | planned |
| OOO-5 | Mispredict recovery | random branch-heavy programs; mispredict with every queue full | co-simulation passes; full-queue x mispredict bins covered | 5 | planned |
| OOO-6 | Serializing instructions | CSR, ECALL, EBREAK, MRET, FENCE, FENCE.I behind long-latency ops | co-simulation passes | 5 | planned |
| OOO-7 | 2-wide rename | random programs with intra-group dependences | intra-group bypass bins covered | 6 | planned |
| OOO-8 | Store queue and commit-time stores | unit test; SBY program-order write property | model match; proof passes | 7 | planned |
| OOO-9 | Store-to-load forwarding | memory-aliasing random profile; directed full, partial and no-overlap cases for each size | each case covered and correct | 7 | planned |
| OOO-10 | Disambiguation | loads behind stores with unknown addresses | loads wait; correct results | 7 | planned |
| OOO-11 | I/O accesses at head | synced-region loads behind speculative work | executed only at the head (assertion) | 7 | planned |
| OOO-12 | JAL at decode | directed and random programs with calls and jumps, aligned and misaligned targets | co-simulation passes; an assertion checks that JAL never allocates a checkpoint or a branch-queue entry | 5 | planned |
| OOO-13 | Two branches in one rename group | random branch-heavy programs; directed pairs of conditional branches and JALRs in one fetch block | the group is split (coverage bin); co-simulation passes | 6 | planned |

### 3.9 Formal (spec 12)

| ID | Feature | Method | Pass criterion | Phase | Status |
|---|---|---|---|---|---|
| FORM-1 | riscv-formal, in-order | checks and CSR checks in spec 12.1 | all pass at the recorded depths; every assertion is reached at that depth after the slow memory paths, or listed as unreachable with the reason | 3 | done: all checks pass (`tb/formal`, `reports/formal_inorder.txt`). `csrc_inc` runs with a patch (decision D-054): riscv-formal's own version has a fault and rejects a correct run, and an added assertion finds a counter that ignores a write |
| FORM-2 | riscv-formal, out-of-order | reduced configuration (spec 12.2), NRET 1 then 2; cover properties for ROB full, ROB wrap-around, each issue queue full, load and store queue full, free list empty, all checkpoints in use | all checks pass at the recorded depths; every cover property is reached within that depth | 5, 6, 7 | planned |
| FORM-3 | Block invariants | SBY properties in spec 12.3, default and reduced sizes | proved (k-induction) or bounded with depth recorded | 5, 7 | planned |
| FORM-4 | Proofs can fail | each formal check run against a mutant that breaks it, with one aimed at each consistency check; a depth that is too small, a timeout, a missing result and a wrapper that assumes too much | the check, the depth guard or the runner fails | 3, 5 | in progress: in-order core done (`tb/formal/check_list.py`, `tb/formal/tests`) |

### 3.10 Random programs and compliance

| ID | Feature | Method | Pass criterion | Phase | Status |
|---|---|---|---|---|---|
| RAND-1 | In-house generator | profiles: hazard-heavy, branch-heavy, memory-aliasing, trap-heavy, CSR, multiply and divide; a fixed list of seeds, and new seeds in every nightly run | at least 10 million retired instructions per core version match Spike on the fixed list, and at least 1 million for each profile; traps do not count | 3 (in-order), 5-7 | in progress: in-order core done (`reports/random_inorder.txt`, `tb/random/tests`) |
| RAND-2 | riscv-dv pygen | default instruction streams | same as RAND-1 | 3 | gap: not used, because it pins packages that do not exist for Python 3.14 and is hardly maintained (decision D-053). There is no second generator; riscv-tests, ACT4 and riscv-formal are the independent sources |
| RAND-3 | Replay | rerun a failing seed | identical failure | 3 | done (`scripts/random_programs.py --replay`, `tb/random/tests/test_random.py`) |
| COMP-1 | ACT4 compliance | the `I`, `M`, `Zicsr` and `Zifencei` suites and the machine-mode tests, on every feature that ISA-1 to ISA-4 test with riscv-tests | all pass | 3 | done: 85 of 85 tests (`reports/act4_inorder.txt`, `tb/act4`) |
| COMP-2 | ACT4 interrupt tests | the `InterruptsSm` suite | all pass | 10 | planned: the core has no interrupt sources before that phase |

**What COMP-1 covers.** The framework calls the machine-mode suites `Sm` and `Exceptions`. Every test runs
in lockstep with Spike, and it compares its own results with those of the Sail model, so two references have
to agree with the core. `tb/act4/tests.txt` lists each test of the six suites:
- 85 tests are built and run. Eight of them compare no value on this core: `I-nop` has no result, and the
  body of the other seven needs supervisor mode. Eight more, `Sm_mcsr_walk-02` to `-09`, compare only zeros,
  because the suite hides the event registers with a mask of 0. They still have to run to the end in
  lockstep.
- 46 tests of `Sm` and `Exceptions` need an extension that the core does not have, and are not built.

`tb/act4/tests` shows that each suite finds an error of the core with Spike turned off. The suites do not
replace the other tests. With Spike off, a core whose FENCE.I does not fetch again passes all of them: the
only FENCE.I test jumps to the new code, and a jump fetches again anyway. They also pass on the mutants
`extra_csr_addresses`, `mtval_has_all_32_bits` and `minstret_counts_traps`. The directed programs find
these four.

### 3.11 Mutation testing

| ID | Mutant | Must be killed by | Phase | Status |
|---|---|---|---|---|
| MUT-1 | forwarding from the wrong stage | PIPE-1, ISA-1 | 3 | done: 4 mutants, each found by both (`reports/mutation_inorder.txt`) |
| MUT-2 | load-use stall removed | CNT-3. No result changes: the instruction waits for the load in EX instead of ID, so only the counters show it | 3 | done (`reports/mutation_inorder.txt`) |
| MUT-3 | trap does not squash a younger store | TRAP-3 | 3 | done (`reports/mutation_inorder.txt`) |
| MUT-4 | `minstret` counts trapping instructions | CNT-1 | 3 | done (`reports/mutation_inorder.txt`) |
| MUT-5 | wrong `mtval` for one cause | TRAP-1 | 3 | done: one mutant for each of the 9 causes (`reports/mutation_inorder.txt`) |
| MUT-6 | free list does not return the previous mapping | OOO-1, FORM-3 | 5 | planned |
| MUT-7 | missed wakeup | OOO-4, random co-simulation | 5 | planned |
| MUT-8 | checkpoint does not restore the free list | OOO-2, OOO-5 | 5 | planned |
| MUT-9 | commit out of order | OOO-3, FORM-2 | 5 | planned |
| MUT-10 | forwarding from the wrong store | OOO-9 | 7 | planned |
| MUT-11 | load passes an older store with an unknown address | OOO-10 | 7 | planned |
| MUT-12 | checkpoint taken before the branch's own rename, so it misses a JALR's `rd` mapping | OOO-2, OOO-5, FORM-3 | 5 | planned |
| MUT-13 | discard of a stale memory response removed (fetch after a redirect, load after a squash) | SVA-4, MEM-2 co-simulation | 2 (fetch), 5 (load) | in progress: fetch side killed by SVA-4 on the core and in `tb/unit/fetch_unit`; load side in Phase 5 |

More mutants are added with each block. A surviving mutant is a test gap and is either fixed by
a new test or recorded here as a gap with its reason. There is no gap in the in-order core.

`scripts/mutation.py` runs every mutant of `tb/harness/tests/mutants.py` and `tb/mutation` with the test that
must find it, first on the correct core and then on the mutant. An error in a block that no program can show is
found by the unit test of the block. A mutant that behaves exactly like the core is not a gap. It needs an
argument for that in `tb/mutation`. Every program must pass on it, and so must the unit test of its block if
there is one, so that a wrong argument fails.

### 3.12 Benchmarks and FPGA build (Phase 4)

| ID | Feature | Method | Pass criterion / coverage | Phase | Status |
|---|---|---|---|---|---|
| PERF-1 | Benchmark results | CoreMark, Dhrystone and all 19 programs of Embench in lockstep with Spike, and again with random memory delays; the long runs of CoreMark without Spike | the suite's own check of the result passes; every instruction compared in lockstep; three cores with an error each make a program of one suite fail its own check | 4 | done (`reports/benchmarks_inorder.txt`, `tb/benchmarks/tests`) |
| PERF-2 | Counters behind the scores | `mcycle` and `minstret` at the end of each program against the counts of the simulator; instructions plus stall cycles against cycles | the same small difference for every program, within 2; the parts add up; two cores with a counter error that lockstep cannot see are found | 4 | done (`tb/benchmarks/tests`) |
| PERF-3 | Benchmark report | the report is made again and compared | same report; it names the sources, the compiler, its flags and the C library; a missing program, a run of CoreMark that is too short and uncommitted sources are refused | 4 | done (`scripts/benchmarks.py`, `tb/benchmarks/tests`) |
| SOC-1 | UART, on-chip RAM, output register, pins and reset of the board | cocotb tests with Python models; the UART receiver looks only at the line | model match; 22 mutants are found, among them a wrong byte enable, a wrong bit time and a repeated response | 4 | done (`tb/unit/uart`, `soc_ram`, `board_output`, `de10lite_top`) |
| SOC-2 | System on chip | every benchmark on the whole SoC, in lockstep with Spike except the long runs of CoreMark; output decoded from the UART pin and compared byte by byte; a second run after a reset; a directed program for the registers and the address map | text, digits, cycles, instructions and stall cycles of the timed part as on the harness with the one-cycle memory; 10 errors in the system are found; a program that does not fit in the RAM does not link | 4 | done (`reports/soc_inorder.txt`, `tb/soc/tests`) |
| FPGA-1 | FPGA build | reports of the vendor tool, checked against the current sources; pins, RAM mode and RAM contents read from them | no negative slack in any corner, no unconstrained path, every warning explained; each of these conditions is shown to fail | 4 | done: 40 MHz with 1.992 ns left in the slowest corner (`reports/fpga_de10lite.txt`, `tb/fpga/tests`) |
| FPGA-2 | Run on the board | CoreMark on the DE10-Lite, serial output compared with the simulation | same output and cycle count, confirmed on the board | 4 | planned |

## 4. Functional coverage goals

Collected in the harness from RVFI and from internal signals exposed for coverage. Goals are 100%
of the bins below unless a bin is shown to be unreachable, which is recorded with its reason.
`tb/cov/goals.py` has the names of all bins and the unreachable ones.

| Group | Bins |
|---|---|
| Instructions | every implemented instruction; every CSR instruction form on every implemented CSR |
| Operands | `rd` = `x0`; `rs1` = `rs2`; `rd` = `rs1`; sign and zero corner values (0, -1, min, max) for ALU and M ops |
| Hazards (in-order) | each forwarding path and operand; load-use; mul/div busy with a dependent |
| Control flow | taken and not-taken for each branch type; JAL, JALR; misaligned target |
| Counters | carry from `mcycle` into `mcycleh`; carry from `minstret` into `minstreth`; a high-low-high read that sees the high word change and repeats |
| Traps | each cause; trap with an older instruction in each later stage; trap during a memory stall; out-of-order: exception at the ROB head with each queue full and during mispredict recovery |
| Memory | each size and alignment; back-pressure on each port; PMA boundary; a fetch response arriving after a redirect, for each number of requests outstanding at the redirect (1 to `IMEM_MAX_OUTSTANDING`); a load response arriving after a squash, for each number outstanding (1 to `DMEM_MAX_OUTSTANDING`; out-of-order core only, because the in-order core never squashes a load after its request, which is recorded as unreachable there) |
| Out-of-order | each queue full; ROB full; free list empty; checkpoints exhausted; mispredict, exception flush and serializing flush with each of these; wakeup from each producer (ALU 0, ALU 1, branch, mul/div, load) to each issue queue; back-to-back ALU wakeup; intra-group dependence (2-wide); two branches in one rename group (group split) |
| LSU | forwarding full, partial, none, per size; load waiting on an unknown store address; store queue full at commit |
| Caches (M3) | hit, miss, evict clean, evict dirty, for loads, stores and fetches |

Verilator line and toggle coverage is reported per block. Uncovered lines are reviewed, then
either covered by a new test or explained in the report. `scripts/code_coverage.py` measures it, and
`tb/cov/code_goals.py` has the explanations. An explanation for a line that is covered is an error. That
Verilator does not count a `case` item that returns is checked with a small module
(`tb/cov/tests/test_verilator_return.py`).

| ID | Goal | Method | Pass criterion | Phase | Status |
|---|---|---|---|---|---|
| COV-1 | Functional coverage | the bins above, in a harness build of their own (`tb/cov`). The random programs alone must hit them; the directed programs are counted apart. Bins that RVFI shows are counted again from the traces by separate code | every bin that applies to the core is hit, or is listed as unreachable with the reason; the check fails when a bin is empty, when a bin listed as unreachable is hit, or when the two counts differ | 3 (in-order groups), 5-7, 9 | in progress: in-order groups done (`reports/coverage_inorder.txt`) |
| COV-2 | Code coverage | Verilator line and toggle coverage over the same programs and the unit tests | every line is covered or explained in the report; toggle coverage is reported without a goal | 3, 5-7, 9 | in progress: in-order core done (`reports/code_coverage_inorder.txt`) |

## 5. Reporting

Each nightly run writes reports under `reports/` (coverage, formal, random sweeps, mutation) with
the RTL tree hash. Checkpoint summaries copy the totals from these reports, never from memory.

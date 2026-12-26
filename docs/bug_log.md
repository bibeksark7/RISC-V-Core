# Bug log

Every real bug found in the RTL, the verification environment or the tooling is recorded
here, including bugs caught before they were committed.

Each entry has:
- **Symptom:** what was observed.
- **How found:** co-simulation mismatch, assertion, formal check, unit test, waveform review,
  or code review.
- **Root cause:** what was actually wrong.
- **Fix:** what changed, with the commit.
- **Regression test:** the test or assertion that now catches it.

---

## 1. Version report shows an error message instead of MISSING for the Sail hash

- **Symptom:** with `sail_riscv_sim` not on `PATH`, `scripts/tool_versions.sh` printed
  `sail_riscv_sim sha256: sha256sum: '': No such file or directory` instead of
  `sail_riscv_sim sha256: MISSING`. The script still exited 1, because the
  `sail_riscv_sim` line above it reported MISSING, so no checkpoint passed wrongly; the
  report line itself was wrong.
- **How found:** code review of the line while handling a shellcheck note (SC2016) on it,
  then confirmed by running the command with Sail removed from `PATH`.
- **Root cause:** the hash was computed with `sh -c 'sha256sum "$(command -v sail_riscv_sim)"
  | cut -d" " -f1'`. Plain `sh` has no `pipefail`, so the pipeline's status was that of
  `cut` (0). `entry()` merges stderr into the output it records, so the output was not empty
  either, and `entry()` took the `sha256sum` error message as the version.
- **Fix:** the hash is now computed by a bash function, `sail_sha256()`, that fails when
  `command -v` finds nothing and runs under the script's `pipefail`. Commit
  `scripts: report a missing Sail model as MISSING`.
- **Regression test:** the phase 0 checkpoint check "version report marks missing tools as
  MISSING" runs the report with an empty tools folder and a minimal `PATH`, and requires
  every tool installed under the tools folder (including the Sail hash) to read `MISSING`
  and the script to exit 1. It fails on the old script and passes on the fixed one.

---

## 2. Memory model unit test measured requests in flight at the wrong point

- **Symptom:** the first run of `tb/harness/test_mem_port` failed its coverage check for the
  "ready 1.0, latency 1" profiles: "never 1 in flight; never 2 in flight", with all 20000
  cycles counted as 0 in flight, although 20000 requests had completed.
- **How found:** unit test (its own coverage check), before the test was committed.
- **Root cause:** the requester sampled its in-flight count after consuming the cycle's
  response but before the cycle's new request was accepted. With latency 1 each response
  arrives in the cycle after its request, so the count was always 0 at that point. The
  coverage check also required 2 in flight, which latency 1 cannot reach: a response always
  frees its slot before the next acceptance.
- **Fix:** the count is taken at the end of the cycle, after acceptance (requests in flight
  across the clock edge), and the check requires the limit only for profiles whose latency can
  exceed 1. Commit `tb: add RAM, memory port model and its unit test` (fixed before it was
  committed).
- **Regression test:** the unit test itself; its coverage line for each profile now shows the
  counts at the clock edge (for latency 1: 20000 cycles with 1 in flight).

---

## 3. RAM bounds check overflowed for huge lengths

- **Symptom:** an HTIF `write` syscall with a length near 2^64 passed the harness's buffer
  check, and the harness then read past RAM and aborted on an internal assertion
  (`Memory::read8: Assertion 'contains(addr, 1)' failed`, exit by SIGABRT) instead of
  stopping with harness status 3. Reproduced with the stub program variant `HUGE_LEN`
  (length 2^64 - 8).
- **How found:** code review of batch 2a (reviewer finding), then reproduced with the new test
  before the fix.
- **Root cause:** `Memory::contains(addr, len)` computed `uint64_t(addr) + len` and compared it
  with the end of RAM. For `len` close to 2^64 the sum wraps to a small value inside RAM, so an
  impossible range was accepted. Every bounds check in the harness (ELF segments, memory
  ports, HTIF block and buffer) goes through this function.
- **Fix:** the check compares `len` with the RAM size and the offset `addr - base` with
  `size - len`, neither of which can wrap. Commit `tb: make the RAM bounds check overflow-free`.
- **Regression test:** `test_fatal_harness_errors[huge-len]` (the `HUGE_LEN` stub program must
  end with status 3 and "is outside RAM"), and nine direct edge cases of `Memory::contains` in
  `tb/harness/test_mem_port` ("memory bounds"), two of which wrap with the old formula.

---

## 4. Sequence generator reported a value for a CSR write to `x0`

- **Symptom:** the first lockstep run of the co-simulation test program stopped at packet 15,
  `csrw mstatus, x15`: `rd_wdata: core 00001800 spike 00000000`.
- **How found:** co-simulation mismatch (the new lockstep checker), before commit.
- **Root cause:** the stub sequence generator's model stored the CSR's old value in the
  record's `rd_wdata` for every CSR instruction, including those whose `rd` is `x0`. RVFI
  requires `rd_wdata` = 0 when `rd_addr` is 0 (spec 10.1), and Spike writes nothing.
- **Fix:** the model sets `rd_wdata` only when `rd` is not `x0`.
- **Regression test:** `test_cosim_program_passes` (every packet of the program, which has CSR
  writes to `x0` in each form, is compared with Spike).

---

## 5. Harness build failed from an empty build directory with Verilator v5.054

- **Symptom:** after switching to the pinned Verilator release, `make -C tb/harness` failed on a
  clean tree with `Can't write file: .../build/harness/stub-nret1/Vtb_top__Syms__Slow.cpp`.
- **How found:** rebuilding from an empty build directory while verifying the Verilator pin.
- **Root cause:** the Makefile relied on Verilator creating the output directory
  `build/harness/<variant>` including its missing parent. Verilator v5.054 creates only the last
  directory level, so the build worked only when `build/harness` already existed.
- **Fix:** the Makefile creates the output directory before running Verilator. Commit
  `scripts: pin Verilator v5.054 built from a clean source tree`.
- **Regression test:** the CI harness job builds from a fresh checkout every run.


---

## 6. Spike build script did not check out Spike's submodule

- **Symptom:** the first run of the CI harness job failed while building Spike:
  `No rule to make target '../softfloat/../berkeley-softfloat-3/source/include/softfloat.h'`.
- **How found:** CI (first run of the harness job, from a fresh runner with no cached tools).
- **Root cause:** at the pinned commit, Spike takes its floating-point library from the
  `berkeley-softfloat-3` submodule. `scripts/build_spike.sh` checked out the pinned commit but
  never initialized submodules, and its clean-tree check did not look at them. On the developer
  machine the source tree had been cloned with its submodule, so the script never needed it.
- **Fix:** the script initializes Spike's submodules at the recorded commits, cleans them, and
  its clean-tree check requires every submodule to be checked out at its recorded commit with no
  changes.
- **Regression test:** the CI harness job builds Spike from a fresh clone whenever the script
  changes (the cache key is the script's hash); the fixed script was also run from an empty tools
  directory on the developer machine.

---

## 7. CI tool cache keys did not include the runner image

- **Symptom:** in the first passing run of the CI harness job, the cache keys were
  `verilator-Linux--<hash>` and `spike-Linux--<hash>`: the runner image part was empty.
- **How found:** reading the CI log of that run.
- **Root cause:** the keys used `${{ env.ImageOS }}`. `ImageOS` is set in the runner's shell
  environment, not in the workflow's `env` context, so the expression was empty. A runner image
  with different system libraries would have restored tools built against the old ones
  (decision D-031 requires the key to change with the image).
- **Fix:** a step reads `ImageOS` from the shell, fails if it is empty, and passes it to both
  cache keys as a step output.
- **Regression test:** the step fails the job if `ImageOS` is missing; the key printed in the CI
  log names the image.

---

## 8. Source tree checks passed when git itself failed

- **Symptom:** none seen in a real run. With `git submodule status` made to fail,
  `submodules_at_pins` in `scripts/checkpoint.sh` passed, and `scripts/build_spike.sh` reported
  an unverified installation as "source tree at the pinned commit, clean" and exited 0. The same
  happened in `build_spike.sh` with `git status` failing.
- **How found:** code review of `tree_at_pin` (reviewer finding), then reproduced with the new
  tests before the fix. The `git status` case was found while writing them.
- **Root cause:** both checks look for bad lines in git's output and pass when there are none. A
  failing git prints nothing on its standard output, which looks the same as a clean tree.
  `tree_at_pin` piped git into a negated `grep -q`, so git's exit status was inverted along with
  grep's, and used `git status` inside `[[ -z "$(...)" ]]`, which discards the exit status.
  `submodules_at_pins` captured the output but ignored the status.
- **Fix:** each git command's output is captured first and the check returns 1 if git failed; only
  then is the saved output examined. Commit `scripts: fail the source tree checks when git fails`.
- **Regression test:** the phase 0 checkpoint checks "submodule check fails when git fails" and
  "Spike source tree check fails when git fails" run both scripts' checks with a stub git that
  fails on `submodule status` or `status`. The second also runs with a working stub, which must be
  accepted, so a pass does not come from a broken setup.

---

## 9. More scripts used git's output without checking that git had succeeded

- **Symptom:** none seen in a real run. After entry 8, every script under `scripts/` was searched
  for the same mistake. With a git that fails, five more checks passed. The worst was the CI
  check: it asked for the runs of an empty commit, `gh` ignores an empty commit filter, and the
  check passed on the successful run of another commit.
- **How found:** search of every git call in `scripts/`, then confirmed for each case with a stub
  git before the fix. The empty commit filter was confirmed with the real `gh`.
- **Root cause:** the same as entry 8: git's output was used, and its exit status was not. All
  cases found, in both entries:

  | Script | Use | With git failing, before the fix |
  |---|---|---|
  | `checkpoint.sh` | `submodules_at_pins`: `git submodule status` | passed (entry 8) |
  | `checkpoint.sh` | `tree_clean`: `git status` | passed |
  | `checkpoint.sh` | `ci_green`: `git rev-parse HEAD` | passed on any commit's successful run |
  | `build_spike.sh` | `tree_at_pin`: `git submodule status` | passed (entry 8) |
  | `build_spike.sh` | `tree_at_pin`: `git status` | passed (entry 8) |
  | `build_verilator.sh` | `git status` before the build | built from an unchecked tree |
  | `build_verilator.sh` | `git status` after the build | accepted the build |
  | `fetch_arch_test.sh` | `git status` | accepted the checkout |
  | `fetch_arch_test.sh` | `git rev-parse --show-toplevel` | failed, but only because the empty path did not match, and with the wrong message |
  | `tool_versions.sh` | `git ls-files` piped to `awk` | left the submodules out of the report and exited 0 |

  The remaining uses were already correct: `tool_versions.sh` checks its other git calls,
  `spike_csr_probe.py` raises an error when a command fails, and plain assignments in scripts
  with `set -e` stop the script.
- **Fix:** each output is captured first, and a git failure fails the check. Commit `scripts:
  check git's exit status wherever its output is used`.
- **Regression test:** `scripts/git_failure_tests.sh`, seven phase 0 checkpoint checks, one for
  each function or script above. Each runs the real check with a stub git that fails on one
  command at a time, and once with git working, which must succeed.

---

## 10. RTL that passed lint and Yosys did not elaborate in Quartus
- **Symptom:** Quartus rejected `pma_check.sv`, `csr_file.sv` and `fetch_unit.sv` with syntax errors,
  and warned that the register array in `regfile.sv` was "assigned a value but never read".
- **How found:** a trial elaboration of the new blocks in Quartus 22.1, before they were used in a
  core. Verilator and Yosys had accepted all of them, and all unit tests passed.
- **Root cause:** Quartus 22.1 supports less of SystemVerilog-2012 than the other two. It needs
  the `generate` keyword around generate blocks, has no `$error` at elaboration and rejects struct
  patterns with member names. The read ports of the register file read the array inside a function,
  and Quartus did not count that as a read. Whether it would have built wrong hardware was not
  examined; the code was changed instead.
- **Fix:** the parameter checks are in `generate` blocks that are left out for Quartus, the struct is
  assigned member by member, and the read ports are written out. Commit `rtl: use only constructs that
  Quartus accepts`.
- **Regression test:** none that runs automatically, because CI has no Quartus. The limits are listed
  in decision D-039, and the trial is repeated for new RTL until the DE10-Lite build in Phase 4.

---

## 11. A stall cycle could count for two causes or for none

- **Symptom:** none seen in a run. In the first version of the in-order core, `mhpmcounter3` (load-use)
  could count a second cycle for the same hazard, and a cycle in which an instruction waited in EX for
  the data of a load in MEM was not counted at all.
- **How found:** code review of the counter events before the core was first simulated. Lockstep
  co-simulation could not have found it, because reads of the custom counters are copied from the core
  (rule S2).
- **Root cause:** the data memory stall was derived from MEM and WB only. When a load in EX itself waited
  for an older load that was just leaving MEM, neither of them reported a stall, and the instruction
  in ID that depended on the waiting load counted its load-use stall early, and again one cycle later.
- **Fix:** an instruction in EX whose operand is not ready counts as a data memory stall, which takes
  priority over load-use (spec section 5.2). Included in commit `rtl: add the five-stage in-order core`.
- **Regression test:** the assertion `a_one_stall_cause` in `tb/sva/inorder_sva.sv` checks in every
  simulation that no cycle counts twice, and fires on the mutant
  `load_use_counted_during_memory_stall`. The assertion `a_every_stall_counts` checks that no cycle
  without an instruction is missed, and fires on the mutant `operand_wait_not_counted`, which puts the
  missing count back.

---

## 12. An assertion had never been seen to fail
- **Symptom:** none. The assertion `a_redirect_aligned` in `tb/sva/fetch_sva.sv` (a redirect target is a
  multiple of 4) held in every run, but no test had ever made it fail, although the verification plan
  requires that of every check.
- **How found:** a new phase 2 checkpoint check, which looks for the message of every assertion in the
  tests. It failed on its first run.
- **Root cause:** the assertion was written with the fetch unit, whose tests cover the other assertions
  of the file. Nothing compared the list of assertions with the list of messages that tests require.
- **Fix:** a test drives the assertion's inputs with a misaligned target and requires the message, and
  with an aligned one, which must pass. The assertion itself was correct. Commit `tests: require every
  assertion to be seen failing`.
- **Regression test:** `tb/unit/port_sva`, and the check `assertions_tested` in `scripts/checkpoint.sh`.

---

## 13. The compliance framework could not be fetched on a new machine

- **Symptom:** in an empty tools folder, `scripts/fetch_arch_test.sh` cloned riscv-arch-test and then refused
  its own clone: "has local changes; refusing to switch commits". Every later run failed in the same way.
- **How found:** a rehearsal of the CI job that builds the compliance tests, with an empty tools folder and
  an empty home folder, before the job was pushed. On the development machine the checkout already
  existed, so nothing showed there.
- **Root cause:** the script clones without a checkout and then looks for local changes. Such a clone has no
  index yet, and git reports every file of the branch as deleted. The script was like this from its first
  version. Its tests used a stub instead of git, so no test made a real clone.
- **Fix:** the script looks for changes only if the checkout has an index. Commit `scripts: fetch the
  compliance framework on a new machine`.
- **Regression test:** `arch_test_first_checkout` in `scripts/git_failure_tests.sh`, a checkpoint check: a first
  fetch works, a second accepts the result, and a changed file is still refused. It fails with the old script.

---

## 14. The coverage build of the harness did not link without optimization

- **Symptom:** `make -C tb/harness coverage COPT=-O0` stopped at the link step with undefined references to
  Spike's functions, such as `processor_t::put_csr`. All other builds linked.
- **How found:** a new test builds a wrong coverage model with `-O0`, as the mutants do. Nobody had built the
  coverage variant in that way before.
- **Root cause:** Verilator puts the libraries in front of the harness's own object files, and Ubuntu's linker
  drops a shared library that nothing before it needs. The optimized builds were saved by chance: their
  simulation code leaves a few functions of the C++ library undefined that Spike's library also exports. Without
  optimization this build has its own copies of them, so Spike's library was dropped before the object files
  that call it.
- **Fix:** the harness links Spike with `--no-as-needed`, which keeps the libraries in any order. Commit `tests:
  count bins inside the core a second time where possible`.
- **Regression test:** `test_wrong_coverage_model_is_found` in `tb/random/tests/test_coverage.py` builds the
  variant with `-O0`. Linking the same objects without the option fails with 16 undefined references.

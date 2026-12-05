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

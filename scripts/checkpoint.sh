#!/usr/bin/env bash
# Phase checkpoint: run every check for a phase and report each one.
#
# Each check prints PASS or FAIL (with the tail of its output on failure).
# The script exits 0 only if every check passes. Checks run on the committed
# tree, so the working tree must be clean.
#
# Usage: scripts/checkpoint.sh <phase>
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
# shellcheck source-path=SCRIPTDIR source=tool_env.sh
source "$SCRIPT_DIR/tool_env.sh"
# shellcheck source-path=SCRIPTDIR source=git_failure_tests.sh
source "$SCRIPT_DIR/git_failure_tests.sh"
cd "$ROOT" || exit 2

failures=0

# check <name> <command...>
check() {
    local name="$1" log
    shift
    if log="$("$@" 2>&1)"; then
        echo "PASS  $name"
    else
        echo "FAIL  $name"
        tail -n 20 <<<"$log" | sed 's/^/        /'
        failures=$((failures + 1))
    fi
}

# ---------------------------------------------------------------- helpers

tree_clean() {
    local status
    status="$(git status --porcelain)" || return 1
    [[ -z "$status" ]] || {
        echo "$status"
        return 1
    }
}

version_report_current() {
    local now rc=0
    now="$("$SCRIPT_DIR/tool_versions.sh")" || rc=1
    if [[ "$rc" -ne 0 ]]; then
        echo "required tools missing:"
        grep ': MISSING$' <<<"$now"
    fi
    diff -u reports/tool_versions.txt - <<<"$now" || rc=1
    return "$rc"
}

# missing_tools_reported: with an empty tools folder and a minimal PATH, every
# tool installed under the tools folder is reported as MISSING (not as an
# error message) and the version report exits 1.
missing_tools_reported() {
    local empty out rc label bad=0
    empty="$(mktemp -d)"
    out="$(TOOLS_DIR="$empty" PATH=/usr/bin:/bin "$SCRIPT_DIR/tool_versions.sh")"
    rc=$?
    rmdir "$empty"
    if [[ "$rc" -ne 1 ]]; then
        echo "exit status $rc, expected 1"
        bad=1
    fi
    for label in "spike" "spike source commit" "sail_riscv_sim" \
        "sail_riscv_sim sha256" "oss-cad-suite release" \
        "riscv-arch-test checked-out commit" "act4 python" "act4 packages"; do
        if ! grep -qxF "$label: MISSING" <<<"$out"; then
            echo "not reported as MISSING: $label"
            grep -F "$label:" <<<"$out"
            bad=1
        fi
    done
    return "$bad"
}

submodules_at_pins() {
    local status
    status="$(git submodule status)" || return 1
    echo "$status"
    ! grep -q '^[-+U]' <<<"$status"
}

act4_runs() {
    "$ACT4_VENV/bin/act" --help >/dev/null &&
        "$ACT4_VENV/bin/python" -m pip check --disable-pip-version-check
}

shell_syntax() {
    local f rc=0
    for f in scripts/*.sh; do
        bash -n "$f" || rc=1
    done
    return "$rc"
}

# -x follows the source lines, so variables set in tool_env.sh count as used.
shell_lint() {
    shellcheck -x scripts/*.sh
}

ruff_clean() {
    "$PROJECT_VENV/bin/ruff" format --check . && "$PROJECT_VENV/bin/ruff" check .
}

# hello_on_spike <exit code>: build the hello-world with that exit code, run it
# on Spike, and require the console line and Spike's exit status to match.
hello_on_spike() {
    local code="$1" build out rc
    build="$ROOT/build/checkpoint/hello-exit$code"
    rm -rf "$build"
    make -s -C sw/hello BUILD="$build" EXIT_CODE="$code" all || return 1
    out="$(spike --isa=rv32im_zicsr_zifencei "$build/hello.elf" 2>&1)"
    rc=$?
    echo "$out"
    echo "spike exit status: $rc"
    grep -qx 'hello from rv32im' <<<"$out" && [[ "$rc" -eq "$code" ]]
}

# ci_green <workflow file>: the workflow has a successful run for HEAD.
ci_green() {
    local workflow="$1" sha conclusions
    # With an empty commit, gh would list the runs of every commit.
    sha="$(git rev-parse HEAD)" || return 1
    conclusions="$(gh run list --workflow "$workflow" --commit "$sha" \
        --json conclusion --jq '.[].conclusion')" || return 1
    echo "runs of $workflow for $sha: ${conclusions:-none}"
    grep -qx success <<<"$conclusions"
}

# docs_present: the phase 1 documents exist and are not empty.
docs_present() {
    local f rc=0
    for f in docs/spec.md docs/verification_plan.md docs/decisions.md docs/bug_log.md; do
        if [[ ! -s "$f" ]]; then
            echo "missing or empty: $f"
            rc=1
        fi
    done
    return "$rc"
}

# csr_report_current: rerunning the Spike CSR probe reproduces the committed report.
csr_report_current() {
    local now
    now="$("$PROJECT_VENV/bin/python" scripts/spike_csr_probe.py)" || return 1
    diff -u reports/spike_csr_map.txt - <<<"$now"
}

# riscv_tests_report_current: every riscv-test gives the result its list
# requires on Spike alone, and the committed report shows these results.
riscv_tests_report_current() {
    local now
    now="$("$PROJECT_VENV/bin/python" scripts/riscv_tests_on_spike.py)" || return 1
    diff -u reports/riscv_tests_spike.txt - <<<"$now"
}

# yosys_checksum_checked: fetch_yosys.sh rejects a download with the wrong
# checksum. A stub curl writes a junk file instead of the archive (no
# network); the script must exit 1 for that reason, install nothing and
# remove its temporary folder.
yosys_checksum_checked() {
    local dir rc=0 out status=0
    dir="$(mktemp -d)"
    # shellcheck disable=SC2016 # the stub expands these, not this script
    stub_command "$dir/curl" 'while [[ "$1" != --output ]]; do shift; done; echo junk >"$2"; echo "stub curl: wrote junk"'
    out="$(TOOLS_DIR="$dir/tools" PATH="$dir:$PATH" "$SCRIPT_DIR/fetch_yosys.sh" 2>&1)" || status=$?
    echo "$out"
    echo "exit status $status; left in the tools folder: $(find "$dir/tools" -mindepth 1 | paste -sd' ')"
    [[ "$status" -eq 1 ]] || rc=1
    grep -q "stub curl: wrote junk" <<<"$out" || rc=1
    grep -q "fetch_yosys: wrong checksum" <<<"$out" || rc=1
    [[ -d "$dir/tools" && -z "$(find "$dir/tools" -mindepth 1)" ]] || rc=1
    rm -r "$dir"
    return "$rc"
}

rtl_checks() {
    "$PROJECT_VENV/bin/python" scripts/check_rtl.py
}

# unit_tests: the cocotb block tests, and the tests of the RTL checks (at most
# 2 jobs).
unit_tests() {
    JOBS=2 "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/unit
}

harness_lint() {
    make -s -C tb/harness lint
}

# harness_tests: build the harness variants and run their tests (at most 2 jobs).
harness_tests() {
    make -s -C tb/harness test JOBS=2 PYTHON="$PROJECT_VENV/bin/python"
}

# lockstep_checker_tested: the Spike lockstep checker catches every injected
# mismatch (verification plan INF-5) and its sync rule and Spike configuration
# tests pass (INF-6, INF-7). Runs after harness_tests, which builds the
# harness. Every row of the injection table must be PASS.
lockstep_checker_tested() {
    local table=build/harness/cosim_injections.txt rows missed
    rm -f "$table"
    "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/harness/tests/test_cosim.py || return 1
    if [[ ! -s "$table" ]]; then
        echo "no injection results in $table"
        return 1
    fi
    rows="$(tail -n +2 "$table" | wc -l)"
    missed="$(tail -n +2 "$table" | grep -vc ' PASS$' || true)"
    echo "$rows injected errors, $missed not caught at the injected packet"
    [[ "$rows" -gt 0 && "$missed" -eq 0 ]]
}

# ----------------------------------------------------------------- phases

phase0() {
    check "working tree is clean" tree_clean
    check "required tools present, version report current" version_report_current
    check "version report marks missing tools as MISSING" missing_tools_reported
    check "submodules checked out at committed pins" submodules_at_pins
    check "clean tree check fails when git fails" tree_clean_needs_git
    check "submodule check fails when git fails" submodule_check_needs_git
    check "CI check fails when git fails" ci_check_needs_git
    check "Spike source tree check fails when git fails" spike_tree_check_needs_git
    check "Verilator source tree check fails when git fails" verilator_tree_check_needs_git
    check "riscv-arch-test checkout check fails when git fails" arch_test_check_needs_git
    check "version report marks submodules as MISSING when git fails" version_report_needs_git
    check "riscv-arch-test checked out at pinned commit" "$SCRIPT_DIR/fetch_arch_test.sh"
    check "ACT4 framework installed" act4_runs
    check "shell scripts parse" shell_syntax
    check "shell scripts pass shellcheck" shell_lint
    check "Python format and lint" ruff_clean
    check "hello-world runs on Spike and passes" hello_on_spike 0
    check "Spike reports a failing program as a failure" hello_on_spike 3
    check "CI fast workflow green for HEAD" ci_green ci.yml
    check "CI full workflow green for HEAD" ci_green full.yml
}

# Phase 1 repeats every phase 0 check, then adds its own.
phase1() {
    phase0
    check "spec, verification plan, decision and bug logs present" docs_present
    check "Spike CSR map report reproducible" csr_report_current
    check "harness top level and stub core pass Verilator lint" harness_lint
    check "harness builds and its tests pass" harness_tests
    check "lockstep checker catches injected mismatches" lockstep_checker_tested
    check "riscv-tests give the listed results on Spike alone" riscv_tests_report_current
    check "Yosys installer rejects a wrong checksum" yosys_checksum_checked
    check "RTL passes lint and synthesis checks" rtl_checks
    check "unit tests pass" unit_tests
}

# ------------------------------------------------------------------- main

if [[ $# -ne 1 ]]; then
    echo "usage: $0 <phase>" >&2
    exit 2
fi
phase="$1"

case "$phase" in
0) phase0 ;;
1) phase1 ;;
*)
    echo "checkpoint: phase $phase has no checks defined yet" >&2
    exit 2
    ;;
esac

echo
if [[ "$failures" -eq 0 ]]; then
    echo "CHECKPOINT $phase: PASS"
else
    echo "CHECKPOINT $phase: FAIL ($failures checks failed)"
    exit 1
fi

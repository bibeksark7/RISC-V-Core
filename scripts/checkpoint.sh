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
# shellcheck source-path=SCRIPTDIR source=act4_gems_tests.sh
source "$SCRIPT_DIR/act4_gems_tests.sh"
# shellcheck source-path=SCRIPTDIR source=act4_env_tests.sh
source "$SCRIPT_DIR/act4_env_tests.sh"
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
        "riscv-arch-test checked-out commit" "act4 gems" "udb libz3.so sha256" \
        "act4 python" "act4 packages"; do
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

# archive_checksum_checked <script>: a script that installs a tool from a pinned archive
# rejects a download with the wrong checksum. A stub curl writes a junk file instead of the
# archive (no network); the script must exit 1 for that reason, install nothing and
# remove its temporary folder.
archive_checksum_checked() {
    local dir rc=0 out status=0
    dir="$(mktemp -d)"
    # shellcheck disable=SC2016 # the stub expands these, not this script
    stub_command "$dir/curl" 'while [[ "$1" != --output ]]; do shift; done; echo junk >"$2"; echo "stub curl: wrote junk"'
    out="$(TOOLS_DIR="$dir/tools" PATH="$dir:$PATH" "$SCRIPT_DIR/$1.sh" 2>&1)" || status=$?
    echo "$out"
    echo "exit status $status; left in the tools folder: $(find "$dir/tools" -mindepth 1 | paste -sd' ')"
    [[ "$status" -eq 1 ]] || rc=1
    grep -q "stub curl: wrote junk" <<<"$out" || rc=1
    grep -q "$1: wrong checksum" <<<"$out" || rc=1
    [[ -d "$dir/tools" && -z "$(find "$dir/tools" -mindepth 1)" ]] || rc=1
    rm -r "$dir"
    return "$rc"
}

# rtl_checks: one module at a time, because Yosys starts one more process for ABC.
rtl_checks() {
    "$PROJECT_VENV/bin/python" scripts/check_rtl.py --jobs 1
}

# unit_tests: the cocotb block tests, and the tests of the RTL checks (at most
# 2 jobs).
unit_tests() {
    JOBS=2 "$SCRIPT_DIR/unit_tests.sh"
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

# hello_on_core <exit code>: the hello-world with that exit code, on the in-order
# core in lockstep. Runs after harness_tests, which builds the harness.
hello_on_core() {
    local code="$1" build out rc=0 want=0
    build="$ROOT/build/checkpoint/hello-exit$code"
    rm -rf "$build"
    make -s -C sw/hello BUILD="$build" EXIT_CODE="$code" all || return 1
    out="$(build/harness/inorder/Vtb "$build/hello.elf" 2>&1)" || rc=$?
    echo "$out"
    echo "harness exit status: $rc"
    [[ "$code" -eq 0 ]] || want=1 # the harness's status for a failing program
    grep -qx 'hello from rv32im' <<<"$out" && grep -q 'cosim compared [1-9]' <<<"$out" &&
        grep -q "exit code $code after" <<<"$out" && [[ "$rc" -eq "$want" ]]
}

# core_report_current: running every program on the core again gives the committed
# report, which names the git tree of rtl/ it was made with.
core_report_current() {
    local now
    now="$("$PROJECT_VENV/bin/python" scripts/core_programs.py --report)" || return 1
    diff -u reports/core_programs.txt - <<<"$now"
}

# core_report_complete [report]: every riscv-test that applies and every directed
# program is in the report and passes, and only the tests that do not apply to
# the core are left out.
core_report_complete() {
    local report="${1:-reports/core_programs.txt}" n rc=0 line
    n="$(find sw/directed -name '*.S' | wc -l)"
    for line in \
        "# 63 riscv-tests x 3 profiles x 3 seeds = 567 runs: 567 pass, 0 do not." \
        "# $n directed programs x 3 profiles x 3 seeds = $((9 * n)) runs: $((9 * n)) pass, 0 do not." \
        "# not run, because they do not apply to the core: rv32ui-p-ma_data, rv32mi-p-pmpaddr, rv32mi-p-zicntr"; do
        grep -qF "$line" "$report" || {
            echo "not in $report: $line"
            rc=1
        }
    done
    return "$rc"
}

# core_report_needs_git: core_programs.py --report fails when git fails, and
# writes no report.
core_report_needs_git() {
    local dir command rc=0 out
    dir="$(mktemp -d)"
    stub_git "$dir"
    for command in status rev-parse; do
        if out="$(FAIL_ON="$command" PASS_ON=1 PATH="$dir:$PATH" \
            "$PROJECT_VENV/bin/python" scripts/core_programs.py --report 2>/dev/null)" || [[ -n "$out" ]]; then
            echo "git $command failing: the report was still written"
            rc=1
        fi
    done
    rm -r "$dir"
    return "$rc"
}

# assertions_tested [folder]: the message of every assertion in tb/sva is required
# by some test, so each one has been seen to fail when those tests pass.
assertions_tested() {
    local folder="${1:-tb/sva}" messages message rc=0
    # shellcheck disable=SC2016 # $error is SystemVerilog
    messages="$(grep -rhoP '\$error\("\K[^"]+' "$folder")" || return 1
    while IFS= read -r message; do
        grep -rqF --include='*.py' -- "$message" tb/harness/tests tb/unit tb/soc/tests || {
            echo "no test requires: $message"
            rc=1
        }
    done <<<"$messages"
    echo "$(wc -l <<<"$messages") assertions"
    return "$rc"
}

# no_planned_rows <phase> [plan]: no row of the verification plan that names the phase
# still has the status "planned".
no_planned_rows() {
    awk -F'|' -v phase="$1" '
        NF >= 7 && $2 ~ /^ [A-Z]+-[0-9]+ $/ {
            split($(NF - 2), words, /[^0-9]+/)
            for (i in words) if (words[i] == phase) {
                rows++
                if ($(NF - 1) ~ /^ *planned/) { print "still planned:" $2; bad = 1 }
                break
            }
        }
        END { print rows + 0 " rows"; exit bad || !rows }' "${2:-docs/verification_plan.md}"
}

# rows_closed <phase> [plan]: every row whose last phase is this one or an earlier
# one is "done" or "gap". A row that continues in a later phase must say that its
# part for this phase is done: "in progress: ... done ...".
rows_closed() {
    awk -F'|' -v phase="$1" '
        NF >= 7 && $2 ~ /^ [A-Z]+-[0-9]+ $/ {
            # The phase column has numbers, ranges ("5-7") and notes in parentheses.
            n = split($(NF - 2), words, /[^0-9]+/)
            last = -1; named = 0
            for (i = 1; i <= n; i++) if (words[i] != "") {
                if (words[i] + 0 > last) last = words[i] + 0
                if (words[i] + 0 == phase) named = 1
            }
            status = $(NF - 1)
            if (last <= phase) {
                rows++
                if (status !~ /^ *(done|gap)/) { print "not closed:" $2 status; bad = 1 }
            } else if (named) {
                rows++
                if (status !~ /^ *(done|gap|in progress:.*done)/) { print "part not done:" $2 status; bad = 1 }
            }
        }
        END { print rows + 0 " rows"; exit bad || !rows }' "${2:-docs/verification_plan.md}"
}

# rows_closed_tested: the rule rejects each status that it must reject.
rows_closed_tested() {
    local plan rc=0 row want
    plan="$(mktemp)"
    while IFS='/' read -r want row; do
        printf '| ID | F | M | P | Phase | Status |\n|---|---|---|---|---|---|\n%s\n' "$row" >"$plan"
        expect_status "$row" "$want" rows_closed 3 "$plan" || rc=1
    done <<'EOF'
ok/| A-1 | f | m | p | 3 | done |
ok/| A-1 | f | m | p | 2 | gap: reason |
ok/| A-1 | f | m | p | 3 (in-order), 5-7 | in progress: in-order part done |
fail/| A-1 | f | m | p | 3 | in progress: half done |
fail/| A-1 | f | m | p | 2, 3 | planned |
fail/| A-1 | f | m | p | 3, 5 | planned |
fail/| A-1 | f | m | p | 3, 5 | in progress |
fail/| A-1 | f | m | p | 5 | done |
EOF
    rm "$plan"
    return "$rc"
}

formal_report_current() {
    "$PROJECT_VENV/bin/python" scripts/formal_checks.py --check-report reports/formal_inorder.txt
}

formal_tests() {
    "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/formal/tests
}

# random_report_current: running the fixed list of random programs again gives the
# committed report. The runner fails if a program does not pass, or if fewer
# instructions were compared than the plan requires (RAND-1).
random_report_current() {
    local now
    now="$("$PROJECT_VENV/bin/python" scripts/random_programs.py --report)" || { tail -n 20 <<<"$now"; return 1; }
    diff -u reports/random_inorder.txt - <<<"$now"
}

# coverage_report_current: measuring the coverage again gives the committed report. The
# script fails if a goal is not met or if the two counts differ (COV-1).
coverage_report_current() {
    local now
    now="$("$PROJECT_VENV/bin/python" scripts/coverage.py --report)" || { grep '^BAD' <<<"$now"; return 1; }
    diff -u reports/coverage_inorder.txt - <<<"$now"
}

random_tests() {
    "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/random/tests
}

# mutation_report_current: running every mutant again gives the committed report. The script
# fails if a mutant is not found as listed, or if a program or a unit test finds one that has a reason
# instead of a test (MUT-1 to MUT-5).
mutation_report_current() {
    local now
    now="$("$PROJECT_VENV/bin/python" scripts/mutation.py --report)" || { grep '^BAD' <<<"$now"; return 1; }
    diff -u reports/mutation_inorder.txt - <<<"$now"
}

mutation_tests() {
    "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/mutation/tests
}

# code_coverage_report_current: measuring the lines and toggles again gives the committed
# report. The script fails if a line is neither covered nor explained (COV-2).
code_coverage_report_current() {
    local now
    now="$("$PROJECT_VENV/bin/python" scripts/code_coverage.py --report)" || { grep '^BAD' <<<"$now"; return 1; }
    diff -u reports/code_coverage_inorder.txt - <<<"$now"
}

code_coverage_tests() {
    "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/cov/tests
}

# act4_report_current: building the compliance tests, if the ones here are not current, and
# running all of them on the core again gives the committed report (COMP-1).
act4_report_current() {
    local now
    "$SCRIPT_DIR/build_act4_tests.sh" >&2 || return 1
    now="$("$PROJECT_VENV/bin/python" scripts/act4_compliance.py --report)" || { grep '^BAD' <<<"$now"; return 1; }
    diff -u reports/act4_inorder.txt - <<<"$now"
}

act4_tests() {
    "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/act4/tests
}

# benchmark_report_current: running every benchmark again gives the committed report. The
# script fails if a result is wrong, if the counters disagree with the simulator, or if a
# program is missing (PERF-1 to PERF-3).
benchmark_report_current() {
    local now
    now="$("$PROJECT_VENV/bin/python" scripts/benchmarks.py --report)" || { grep '^BAD' <<<"$now"; return 1; }
    diff -u reports/benchmarks_inorder.txt - <<<"$now"
}

benchmark_tests() {
    "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/benchmarks/tests
}

# coremark_unchanged: CoreMark's own check of the sources that a port may not change.
coremark_unchanged() {
    make -s -C third_party/coremark check
}

# soc_report_current: running every benchmark on the system on chip again gives the committed
# report. The script fails if a program differs from its run on the harness or from Spike, or
# if a byte on the serial line is not the one that the program wrote (SOC-2).
soc_report_current() {
    local now
    now="$("$PROJECT_VENV/bin/python" scripts/soc_programs.py --report)" || { grep '^BAD' <<<"$now"; return 1; }
    diff -u reports/soc_inorder.txt - <<<"$now"
}

soc_tests() {
    "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/soc/tests
}

# fpga_build_current: the FPGA build was made from the sources in this commit, and its report
# has no negative slack, no path without a constraint and no unexplained warning (FPGA-1).
# Quartus is not needed for this.
fpga_build_current() {
    "$PROJECT_VENV/bin/python" scripts/fpga_build.py --check
}

fpga_tests() {
    "$PROJECT_VENV/bin/python" -m pytest -q -p no:cacheprovider tb/fpga/tests
}

# fpga_trial_current: the trial compile was made from the core in this commit. Quartus is not
# needed for this.
fpga_trial_current() {
    "$PROJECT_VENV/bin/python" scripts/fpga_core_trial.py --check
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
    check "riscv-arch-test fetch works without a checkout" arch_test_first_checkout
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
    check "Yosys installer rejects a wrong checksum" archive_checksum_checked fetch_yosys
    check "Sail installer rejects a wrong checksum" archive_checksum_checked fetch_sail
    check "ACT4 gem setup rejects a wrong checksum" act4_checksum_checked
    check "ACT4 Python setup rejects a wrong checksum or a missing one" act4_env_checksum_checked
    check "ACT4 gems never download a program themselves" act4_gems_offline
    check "RTL passes lint and synthesis checks" rtl_checks
    check "unit tests pass" unit_tests
}

# Phase 2 repeats every phase 1 check, which include the RTL checks, the unit
# tests and the tests of the core on the harness, then adds its own.
phase2() {
    phase1
    check "hello-world passes on the in-order core" hello_on_core 0
    check "a failing program on the core is reported as a failure" hello_on_core 3
    check "core report reproducible for the current RTL" core_report_current
    check "core report has every program, all passing" core_report_complete
    check "core report fails when git fails" core_report_needs_git
    check "every assertion is required to fire by a test" assertions_tested
    check "no phase 2 row of the verification plan is left as planned" no_planned_rows 2
}

# Phase 3 repeats every phase 2 check, then adds its own.
phase3() {
    phase2
    check "every formal check passes and finds its mutant, for the current sources" formal_report_current
    check "formal runner reports every kind of worthless check" formal_tests
    check "random programs of the fixed list pass, report reproducible" random_report_current
    check "every coverage goal is met, report reproducible" coverage_report_current
    check "random programs find errors, worthless sweeps and coverage fail" random_tests
    check "every mutant is found by its test, report reproducible" mutation_report_current
    check "missing tests and wrong reasons for mutants fail" mutation_tests
    check "every line is covered or explained, report reproducible" code_coverage_report_current
    check "uncovered lines and stale explanations fail" code_coverage_tests
    check "every compliance test of the list passes, report reproducible" act4_report_current
    check "compliance suites find wrong cores, incomplete runs fail" act4_tests
    check "rule for closed rows of the verification plan is tested" rows_closed_tested
    check "every phase 3 row of the verification plan is closed" rows_closed 3
}

# Phase 4 repeats every phase 3 check, then adds its own.
phase4() {
    phase3
    check "CoreMark sources are unchanged" coremark_unchanged
    check "every benchmark passes in simulation, report reproducible" benchmark_report_current
    check "wrong results, wrong counters and missing benchmarks fail" benchmark_tests
    check "every benchmark on the system on chip equals the harness, report reproducible" soc_report_current
    check "errors in the system on chip and in its programs are found" soc_tests
    check "FPGA build report passes and belongs to the current sources" fpga_build_current
    check "each condition of the FPGA build report can fail" fpga_tests
    check "trial compile report belongs to the current core" fpga_trial_current
    check "every phase 4 row of the verification plan is closed" rows_closed 4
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
2) phase2 ;;
3) phase3 ;;
4) phase4 ;;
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

# shellcheck shell=bash
# Negative tests for every script that acts on git's output: when git fails,
# the check or script must fail, not take the missing output for "clean".
# Sourced by checkpoint.sh, which defines the checks tested here.
#
# Each test runs the real check or script with a stub git first on PATH, once
# with git working (it must succeed, so that a failure is not caused by the
# test's own setup) and once for each git command whose output it uses. The
# scripts that build or download run on a made-up tools folder with stub
# build tools, so no test reaches the network or a real build.

REAL_GIT="$(command -v git)"

# stub_git <folder>: put a git in <folder>, controlled by the environment:
#   FAIL_ON   command to fail on, as its first words after any -C <path>
#             ("status", "submodule status"); "none" fails on nothing
#   FAIL_FROM fail only from this call of FAIL_ON on (default 1)
#   HEAD_IS   answer to "rev-parse HEAD"
#   PASS_ON   if set, every other command goes to the real git; otherwise it
#             succeeds without output
stub_git() {
    rm -f "$1/calls"
    cat >"$1/git" <<STUB
#!/usr/bin/env bash
args=("\$@")
path=
[[ "\$1" == -C ]] && path="\$2" && shift 2
if [[ "\$* " == "\$FAIL_ON "* ]]; then
    echo x >>"$1/calls"
    if [[ "\$(wc -l <"$1/calls")" -ge "\${FAIL_FROM:-1}" ]]; then
        echo "stub git: \$* failed" >&2
        exit 128
    fi
fi
[[ -n "\${PASS_ON:-}" ]] && exec "$REAL_GIT" "\${args[@]}"
case "\$*" in
"rev-parse HEAD") echo "\$HEAD_IS" ;;
"rev-parse --show-toplevel") echo "\$path" ;;
esac
exit 0
STUB
    chmod +x "$1/git"
}

# stub_command <file> <shell line>: an executable that runs the line.
stub_command() {
    printf '#!/usr/bin/env bash\n%s\n' "$2" >"$1"
    chmod +x "$1"
}

# expect_status <label> <expected: ok or fail> <command...>: run the command
# and compare its outcome. Prints one line; on a wrong outcome also the output.
expect_status() {
    local label="$1" want="$2" out rc=0 got
    shift 2
    out="$("$@" 2>&1)" || rc=$?
    got=fail
    [[ "$rc" -eq 0 ]] && got=ok
    echo "$label: exit status $rc, expected $want"
    [[ "$got" == "$want" ]] && return 0
    echo "$out"
    return 1
}

# pinned <script> <variable>: a pinned commit, read from the script.
pinned() {
    sed -n "s/^$2=\"\(.*\)\"\$/\1/p" "$SCRIPT_DIR/$1"
}

tree_clean_needs_git() {
    local dir rc=0
    dir="$(mktemp -d)"
    stub_git "$dir"
    FAIL_ON=none PATH="$dir:$PATH" expect_status "git working" ok tree_clean || rc=1
    FAIL_ON=status PATH="$dir:$PATH" expect_status "status failing" fail tree_clean || rc=1
    rm -r "$dir"
    return "$rc"
}

submodule_check_needs_git() {
    local dir rc=0
    dir="$(mktemp -d)"
    stub_git "$dir"
    FAIL_ON=none PATH="$dir:$PATH" expect_status "git working" ok submodules_at_pins || rc=1
    FAIL_ON="submodule status" PATH="$dir:$PATH" \
        expect_status "submodule status failing" fail submodules_at_pins || rc=1
    rm -r "$dir"
    return "$rc"
}

# With no commit, gh lists the runs of every commit, so the stub gh reports a
# successful run whatever it is asked.
ci_check_needs_git() {
    local dir rc=0
    dir="$(mktemp -d)"
    stub_git "$dir"
    stub_command "$dir/gh" "echo success"
    FAIL_ON=none HEAD_IS=0123456 PATH="$dir:$PATH" \
        expect_status "git working" ok ci_green ci.yml || rc=1
    FAIL_ON="rev-parse HEAD" PATH="$dir:$PATH" \
        expect_status "rev-parse HEAD failing" fail ci_green ci.yml || rc=1
    rm -r "$dir"
    return "$rc"
}

# build_spike.sh accepts an installation without a stamp only when git
# confirms its source tree.
spike_tree_check_needs_git() {
    local dir fails want rc=0 commit
    commit="$(pinned build_spike.sh SPIKE_COMMIT)"
    dir="$(mktemp -d)"
    mkdir -p "$dir/tools/spike/bin" "$dir/tools/spike/lib" "$dir/tools/src/riscv-isa-sim/.git"
    stub_command "$dir/tools/spike/bin/spike" "exit 0"
    touch "$dir/tools/spike/lib/libriscv.so"
    for fails in none "rev-parse HEAD" "submodule status" status; do
        stub_git "$dir"
        want=fail
        [[ "$fails" == none ]] && want=ok
        FAIL_ON="$fails" HEAD_IS="$commit" TOOLS_DIR="$dir/tools" PATH="$dir:$PATH" \
            expect_status "failing: $fails" "$want" "$SCRIPT_DIR/build_spike.sh" || rc=1
    done
    rm -r "$dir"
    return "$rc"
}

# build_verilator.sh checks the source tree before and after the build. The
# stub build tools install a verilator with the right version string, so a run
# that skips either check ends in success.
verilator_tree_check_needs_git() {
    local dir src fails from want rc=0 commit
    commit="$(pinned build_verilator.sh VERILATOR_COMMIT)"
    dir="$(mktemp -d)"
    src="$dir/tools/src/verilator"
    mkdir -p "$src/.git"
    stub_command "$dir/autoconf" "exit 0"
    stub_command "$src/configure" "exit 0"
    stub_command "$dir/built" "echo 'Verilator 0 rev $(pinned build_verilator.sh VERILATOR_TAG)'"
    stub_command "$dir/make" "[[ \"\$1\" != install ]] || install -D '$dir/built' '$dir/tools/verilator/bin/verilator'"
    while read -r from fails; do
        rm -rf "$dir/tools/verilator"
        stub_git "$dir"
        want=fail
        [[ "$fails" == none ]] && want=ok
        FAIL_ON="$fails" FAIL_FROM="$from" HEAD_IS="$commit" TOOLS_DIR="$dir/tools" PATH="$dir:$PATH" \
            expect_status "failing: $fails (from call $from)" "$want" \
            "$SCRIPT_DIR/build_verilator.sh" || rc=1
    done <<<$'1 none\n1 rev-parse HEAD\n1 status\n2 status'
    rm -r "$dir"
    return "$rc"
}

arch_test_check_needs_git() {
    local dir fails want rc=0 commit
    commit="$(pinned fetch_arch_test.sh ARCH_TEST_COMMIT)"
    dir="$(mktemp -d)"
    mkdir -p "$dir/tools/src/riscv-arch-test/.git"
    : >"$dir/tools/src/riscv-arch-test/.git/index"
    for fails in none "rev-parse --show-toplevel" status "rev-parse HEAD"; do
        stub_git "$dir"
        want=fail
        [[ "$fails" == none ]] && want=ok
        FAIL_ON="$fails" HEAD_IS="$commit" TOOLS_DIR="$dir/tools" PATH="$dir:$PATH" \
            expect_status "failing: $fails" "$want" "$SCRIPT_DIR/fetch_arch_test.sh" || rc=1
    done
    rm -r "$dir"
    return "$rc"
}

# arch_test_first_checkout: fetch_arch_test.sh works on a machine without the checkout, accepts
# its own result, and refuses it after a change. The source is the checkout of this machine.
arch_test_first_checkout() {
    local dir rc=0 url="$TOOLS_DIR/src/riscv-arch-test"
    mkdir -p build
    dir="$(mktemp -d "$PWD/build/fetch.XXXXXX")" # on the disk of the checkout, so git links the objects
    ARCH_TEST_URL="$url" TOOLS_DIR="$dir" expect_status "no checkout yet" ok "$SCRIPT_DIR/fetch_arch_test.sh" || rc=1
    ARCH_TEST_URL="$url" TOOLS_DIR="$dir" expect_status "checkout complete" ok "$SCRIPT_DIR/fetch_arch_test.sh" || rc=1
    echo change >>"$dir/src/riscv-arch-test/README.md" || rc=1
    ARCH_TEST_URL="$url" TOOLS_DIR="$dir" expect_status "changed file" fail "$SCRIPT_DIR/fetch_arch_test.sh" || rc=1
    rm -rf "$dir"
    return "$rc"
}

# version_report_needs_git: with one git command failing, the report exits 1
# and exactly the lines that depend on it read MISSING.
version_report_needs_git() {
    local dir fails lines out rc want bad=0
    dir="$(mktemp -d)"
    while IFS='|' read -r fails want; do
        stub_git "$dir"
        rc=0
        out="$(FAIL_ON="$fails" PASS_ON=1 PATH="$dir:$PATH" "$SCRIPT_DIR/tool_versions.sh" 2>/dev/null)" || rc=$?
        lines="$(sed -n 's/: MISSING$//p' <<<"$out" | paste -sd,)"
        echo "failing: $fails: exit status $rc, MISSING: ${lines:-nothing}"
        if [[ "$rc" -ne 1 || "$lines" != "$want" ]]; then
            echo "expected exit status 1, MISSING: $want"
            bad=1
        fi
    done <<'CASES'
ls-files|third_party
status|verilator source tree
rev-parse HEAD|spike source commit,verilator source commit,riscv-arch-test checked-out commit
CASES
    rm -r "$dir"
    return "$bad"
}

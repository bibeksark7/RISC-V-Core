#!/usr/bin/env bash
# Runs the harness tests in tb/harness/tests, one pytest process per file, two
# at a time. "make -C tb/harness test" builds the harness and then runs this.
# The mutants that the tests need are built first, JOBS at a time (default 2), so that
# no test file builds with several jobs while another one runs.
#
#   scripts/harness_tests.sh <python interpreter>
#
# The output of a file is printed when it is done. Exits 1 if a file fails or if
# there is none.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

export python="$1"

# The make that runs this passes its JOBS on in MAKEFLAGS, where it would win over JOBS=1 below.
unset MAKEFLAGS MFLAGS

PYTHONPATH=tb/harness/tests "$python" -c 'import mutants; mutants.build_mutants()'
export JOBS=1

run_file() {
    local out status=0
    out="$("$python" -m pytest -q -p no:cacheprovider "$1" 2>&1)" || status=$?
    printf '== %s: %s\n%s\n' "$1" "$([[ "$status" -eq 0 ]] && echo passed || echo FAILED)" "$out"
    return "$status"
}
export -f run_file

files=(tb/harness/tests/test_*.py)
[[ -e "${files[0]}" ]] || { echo "harness_tests: no tests found" >&2; exit 1; }

# shellcheck disable=SC2016 # expanded by the inner shell
if printf '%s\0' "${files[@]}" | xargs -0 -n 1 -P 2 bash -c 'run_file "$1"' _; then
    echo "harness_tests: ${#files[@]} files passed"
else
    echo "harness_tests: FAILED" >&2
    exit 1
fi

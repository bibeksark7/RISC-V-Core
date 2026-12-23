#!/usr/bin/env bash
# Runs all unit tests in tb/unit, one pytest process per test folder.
#
#   scripts/unit_tests.sh
#
# At most JOBS folders run at a time (default 2), each with one compiler. The
# output of a folder is printed when it is done. Exits 1 if a folder fails or
# if no test folder is found. UNIT_SEED is passed on (see tb/unit/unit_util.py).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
# shellcheck source=scripts/tool_env.sh
source scripts/tool_env.sh

python="$PROJECT_VENV/bin/python"
[[ -x "$python" ]] || python=python
export python

run_folder() {
    local out status=0
    out="$(JOBS=1 "$python" -m pytest -q -p no:cacheprovider -rP "$1" 2>&1)" || status=$?
    # Of a passed folder, only the result lines of its tests.
    if [[ "$status" -eq 0 ]]; then
        out="$(grep -E '^  |UNIT_SEED=| passed' <<<"$out")"
    fi
    printf '== %s: %s\n%s\n' "$1" "$([[ "$status" -eq 0 ]] && echo passed || echo FAILED)" "$out"
    return "$status"
}
export -f run_folder

mapfile -t folders < <(find tb/unit -name 'test_*.py' -printf '%h\n' | sort -u)
[[ "${#folders[@]}" -gt 0 ]] || { echo "unit_tests: no tests found" >&2; exit 1; }

# shellcheck disable=SC2016 # expanded by the inner shell
if printf '%s\0' "${folders[@]}" |
    xargs -0 -n 1 -P "${JOBS:-2}" bash -c 'run_folder "$1"' _; then
    echo "unit_tests: ${#folders[@]} folders passed"
else
    echo "unit_tests: FAILED" >&2
    exit 1
fi

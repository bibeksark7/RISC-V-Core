#!/usr/bin/env bash
# Build the compliance tests of the ACT4 framework for this core, in build/act4/tests.
#
# testgen writes the test programs of the suites, and the framework selects those that apply to the
# configuration in tb/act4/config. It runs each on the Sail model, puts the values that Sail
# computed into the program, and builds an ELF file that compares its own values with them.
#
# Everything runs in the offline environment of act4_offline, with the pinned framework, gems and
# Sail model. The result also has two text files:
#   selection.txt   every test of the suites: built, or which extension the core does not have
#   built.txt       the key (below) and the versions of the tools
#
# The key is a hash of the configuration and of the scripts that hold the pinned versions. Tests
# with the current key are left as they are. The compiler is not part of the key, but is in built.txt.
#
# Usage: scripts/build_act4_tests.sh          needs setup_act4_env.sh, setup_act4_gems.sh, fetch_sail.sh
#        scripts/build_act4_tests.sh --key    only prints the key
set -euo pipefail

SUITES=(I M Zicsr Zifencei Sm Exceptions)
JOBS=2

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$SCRIPT_DIR/.."
# shellcheck source-path=SCRIPTDIR source=tool_env.sh
source "$SCRIPT_DIR/tool_env.sh"

key="$(sha256sum tb/act4/config/* scripts/{build_act4_tests,fetch_arch_test,fetch_sail,setup_act4_env,setup_act4_gems,tool_env}.sh \
    scripts/{act4_framework,uvlock_requirements}.py | sha256sum | cut -c1-16)"
if [[ "${1:-}" == --key ]]; then
    echo "$key"
    exit 0
fi

out="build/act4/tests"
if [[ -e "$out/built.txt" && "$(head -n 1 "$out/built.txt")" == "key: $key" ]]; then
    echo "compliance tests already built: $key"
    exit 0
fi

src="$("$SCRIPT_DIR/fetch_arch_test.sh")"
sail="$("$SCRIPT_DIR/fetch_sail.sh")"
[[ "$(command -v sail_riscv_sim)" -ef "$sail" ]] || {
    echo "build_act4_tests: another sail_riscv_sim comes first in PATH" >&2
    exit 1
}
act4_offline

new="$PWD/build/act4/new"
rm -rf "$new"
mkdir -p "$new/generated" "$new/tests"
# The checkout must stay unchanged, so the tests are written next to a copy of its headers.
cp -r "$src/tests/env" "$new/generated/env"
"$ACT4_VENV/bin/testgen" "$src/testplans" -o "$new/generated" --jobs "$JOBS" --extensions "$(IFS=,; echo "${SUITES[*]}")"
"$ACT4_VENV/bin/python" scripts/act4_framework.py build "$PWD/tb/act4/config/test_config.yaml" \
    --workdir "$new/work" --test-dir "$new/generated" --coverpoint-dir "$src/coverpoints" \
    --extensions "$(IFS=,; echo "${SUITES[*]}")" --jobs "$JOBS"

work="$new/work/rv-ooo-core"
for suite in "${SUITES[@]}"; do
    mkdir "$new/tests/$suite"
    cp "$work"/elfs/*/"$suite"/*.elf "$new/tests/$suite/"
done
"$ACT4_VENV/bin/python" scripts/act4_framework.py selection "$new/generated" "$work" "${SUITES[@]}" >"$new/tests/selection.txt"
{
    echo "key: $key"
    echo "riscv-arch-test: $(git -C "$src" rev-parse HEAD)"
    echo "sail_riscv_sim: $("$sail" --version)"
    echo "gcc: $(riscv64-unknown-elf-gcc -dumpfullversion)"
    echo "assembler: $(riscv64-unknown-elf-as --version | awk 'NR == 1 { print $NF }')"
} >"$new/tests/built.txt"
rm -rf "$out"
mv "$new/tests" "$out"
rm -r "$new"
"$SCRIPT_DIR/fetch_arch_test.sh" >/dev/null # the checkout is still unchanged
echo "built $(find "$out" -name '*.elf' | wc -l) compliance tests: $key"

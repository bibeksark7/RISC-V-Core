#!/usr/bin/env bash
# Build and install the pinned Spike (riscv-isa-sim) from a clean source tree
# (decision D-005).
#
# The same script runs on the developer machine and in CI, so the harness
# links the same Spike in both. The source, with its submodules at the commits
# the pinned commit records, is checked out into $TOOLS_DIR/src/riscv-isa-sim
# and installed into $TOOLS_DIR/spike. A successful build writes the commit to
# $TOOLS_DIR/spike/.source-commit.
#
# An existing installation is kept when its stamp names the pinned commit, or,
# for an installation made before the stamp existed, when the source tree is
# at the pinned commit with no local changes.
#
# Build dependencies (Ubuntu): git, make, g++, device-tree-compiler,
# libboost-regex-dev, libboost-system-dev.
#
# Usage: scripts/build_spike.sh     (JOBS=<n> sets make -j, default 2)
set -euo pipefail

SPIKE_COMMIT="7df94dc089650d157b48cfb2f6bf935166fc6124"
SPIKE_URL="https://github.com/riscv-software-src/riscv-isa-sim.git"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source-path=SCRIPTDIR source=tool_env.sh
source "$SCRIPT_DIR/tool_env.sh"
JOBS="${JOBS:-2}"
SRC="$TOOLS_DIR/src/riscv-isa-sim"
PREFIX="$TOOLS_DIR/spike"
STAMP="$PREFIX/.source-commit"

# tree_at_pin: the source tree is at the pinned commit, every submodule is
# checked out at its recorded commit, and nothing is modified or untracked.
# Each git command's output is captured first, so a git failure fails the
# check instead of looking like empty (clean) output.
tree_at_pin() {
    local head modules changes
    [[ -d "$SRC/.git" ]] || return 1
    head="$(git -C "$SRC" rev-parse HEAD)" || return 1
    [[ "$head" == "$SPIKE_COMMIT" ]] || return 1
    modules="$(git -C "$SRC" submodule status --recursive)" || return 1
    if grep -q '^[^ ]' <<<"$modules"; then
        return 1
    fi
    changes="$(git -C "$SRC" status --porcelain --ignore-submodules=none)" || return 1
    [[ -z "$changes" ]]
}

clean_tree() {
    git -C "$SRC" clean -qxdf
    git -C "$SRC" submodule foreach --quiet --recursive git clean -qxdf
}

if [[ -x "$PREFIX/bin/spike" && -f "$PREFIX/lib/libriscv.so" ]]; then
    if [[ -f "$STAMP" && "$(cat "$STAMP")" == "$SPIKE_COMMIT" ]]; then
        echo "spike $SPIKE_COMMIT already installed (stamp)"
        exit 0
    fi
    if [[ ! -f "$STAMP" ]] && tree_at_pin; then
        echo "spike $SPIKE_COMMIT already installed (source tree at the pinned commit, clean)"
        exit 0
    fi
fi

mkdir -p "$TOOLS_DIR/src"
if [[ ! -d "$SRC/.git" ]]; then
    git clone --quiet --no-checkout "$SPIKE_URL" "$SRC"
fi
git -C "$SRC" fetch --quiet --depth 1 origin "$SPIKE_COMMIT"
git -C "$SRC" checkout --quiet --detach "$SPIKE_COMMIT"
git -C "$SRC" submodule update --quiet --init --recursive
clean_tree
if ! tree_at_pin; then
    echo "spike source tree is not at $SPIKE_COMMIT, has local changes, or git failed:" >&2
    git -C "$SRC" submodule status --recursive >&2 || true
    git -C "$SRC" status --short >&2 || true
    exit 1
fi

rm -rf "$PREFIX"
mkdir -p "$SRC/build"
(
    cd "$SRC/build"
    ../configure --prefix="$PREFIX"
    make -j "$JOBS"
    make install
)
clean_tree
if ! tree_at_pin; then
    echo "the build changed tracked files in the spike source tree, or git failed" >&2
    exit 1
fi
echo "$SPIKE_COMMIT" >"$STAMP"
echo "installed: $("$PREFIX/bin/spike" --help 2>&1 | head -n 1)"

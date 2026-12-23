#!/usr/bin/env bash
# Build and install the pinned Verilator release from a clean source tree.
#
# The same script runs on the developer machine and in CI, so both use the
# same Verilator. The source is checked out at the pinned tag's commit into
# $TOOLS_DIR/src/verilator, the tree must be clean before the build, and the
# result is installed into $TOOLS_DIR/verilator, which scripts/tool_env.sh
# puts first on PATH. After installing, the version string is checked: it
# must name the pinned release and must not carry the "(mod)" mark that
# Verilator adds when built from a modified tree.
#
# Build dependencies (Ubuntu): git, make, autoconf, g++, flex, bison, libfl2,
# libfl-dev, zlib1g-dev, help2man, perl, python3.
#
# Usage: scripts/build_verilator.sh     (JOBS=<n> sets make -j, default 2)
set -euo pipefail

VERILATOR_TAG="v5.054"
VERILATOR_COMMIT="bbb60a403932a9f695cb6ff001ceb73de6ad9234"
VERILATOR_URL="https://github.com/verilator/verilator.git"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source-path=SCRIPTDIR source=tool_env.sh
source "$SCRIPT_DIR/tool_env.sh"
JOBS="${JOBS:-2}"
SRC="$TOOLS_DIR/src/verilator"
PREFIX="$TOOLS_DIR/verilator"
WANT="rev $VERILATOR_TAG"

# tree_clean: no tracked file differs from the checked-out commit. git's output
# is captured first, so a git failure fails the check instead of looking like
# empty (clean) output.
tree_clean() {
    local changes
    changes="$(git -C "$SRC" status --porcelain)" || return 1
    [[ -z "$changes" ]]
}

installed_ok() {
    local v
    [[ -x "$PREFIX/bin/verilator" ]] || return 1
    v="$("$PREFIX/bin/verilator" --version)" || return 1
    [[ "$v" == *"$WANT" ]] && [[ "$v" != *"(mod)"* ]]
}

if installed_ok; then
    echo "verilator $VERILATOR_TAG already installed: $("$PREFIX/bin/verilator" --version)"
    exit 0
fi

mkdir -p "$TOOLS_DIR/src"
if [[ ! -d "$SRC/.git" ]]; then
    git clone --quiet --no-checkout "$VERILATOR_URL" "$SRC"
fi
git -C "$SRC" fetch --quiet --depth 1 origin "refs/tags/$VERILATOR_TAG:refs/tags/$VERILATOR_TAG"
git -C "$SRC" checkout --quiet --detach "$VERILATOR_TAG"
head="$(git -C "$SRC" rev-parse HEAD)"
if [[ "$head" != "$VERILATOR_COMMIT" ]]; then
    echo "tag $VERILATOR_TAG is at $head, expected $VERILATOR_COMMIT" >&2
    exit 1
fi
# Start from a clean tree: remove build products of any earlier attempt, then
# refuse to build if tracked files differ from the tag.
git -C "$SRC" clean -qxdf
if ! tree_clean; then
    echo "verilator source tree has local changes, or git failed:" >&2
    git -C "$SRC" status --short >&2 || true
    exit 1
fi

(
    cd "$SRC"
    unset VERILATOR_ROOT
    autoconf
    ./configure --prefix="$PREFIX"
    make -j "$JOBS"
    make install
)

if ! tree_clean; then
    echo "the build changed tracked files in the source tree, or git failed:" >&2
    git -C "$SRC" status --short >&2 || true
    exit 1
fi
if ! installed_ok; then
    echo "installed verilator does not report '$WANT' without '(mod)':" >&2
    "$PREFIX/bin/verilator" --version >&2 || true
    exit 1
fi
echo "installed: $("$PREFIX/bin/verilator" --version)"

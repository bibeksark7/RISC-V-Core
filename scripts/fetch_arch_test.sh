#!/usr/bin/env bash
# Fetch riscv-arch-test (ACT4 framework) at the pinned commit.
#
# The checkout lives outside the repository, under $TOOLS_DIR (default
# $HOME/tools). Re-running is safe: an existing checkout is fetched only if the
# pinned commit is missing, then moved to the pinned commit (detached HEAD).
# The script fails if the checkout has local changes or ends on another commit.
#
# Usage: scripts/fetch_arch_test.sh        prints the checkout path on success
set -euo pipefail

# Another URL is only for tests: the commit decides what is checked out.
ARCH_TEST_URL="${ARCH_TEST_URL:-https://github.com/riscv-non-isa/riscv-arch-test.git}"
# act4 branch, 2026-11-30. Expects Sail 0.16.
ARCH_TEST_COMMIT="839fb90cfabd1fca46833a3bc0c80f961988593d"

TOOLS_DIR="${TOOLS_DIR:-$HOME/tools}"
DEST="$TOOLS_DIR/src/riscv-arch-test"

die() {
    echo "fetch_arch_test: $*" >&2
    exit 1
}

if [[ ! -e "$DEST" ]]; then
    mkdir -p "$(dirname "$DEST")"
    git clone --quiet --no-checkout "$ARCH_TEST_URL" "$DEST"
fi

[[ -d "$DEST/.git" ]] || die "$DEST exists but is not a git checkout"
top="$(git -C "$DEST" rev-parse --show-toplevel)" || die "git failed in $DEST"
[[ "$top" == "$(cd "$DEST" && pwd -P)" ]] ||
    die "$DEST is not the top of its own git checkout"

if ! git -C "$DEST" cat-file -e "${ARCH_TEST_COMMIT}^{commit}" 2>/dev/null; then
    git -C "$DEST" fetch --quiet origin
fi
git -C "$DEST" cat-file -e "${ARCH_TEST_COMMIT}^{commit}" ||
    die "pinned commit $ARCH_TEST_COMMIT not found upstream"

# A clone without a checkout has no index yet, and git would call every file deleted.
if [[ -e "$DEST/.git/index" ]]; then
    changes="$(git -C "$DEST" status --porcelain --untracked-files=no)" ||
        die "git status failed in $DEST"
    if [[ -n "$changes" ]]; then
        die "$DEST has local changes; refusing to switch commits"
    fi
fi

git -C "$DEST" -c advice.detachedHead=false checkout --quiet "$ARCH_TEST_COMMIT"

actual="$(git -C "$DEST" rev-parse HEAD)"
[[ "$actual" == "$ARCH_TEST_COMMIT" ]] || die "checkout is at $actual, expected $ARCH_TEST_COMMIT"

echo "$DEST"

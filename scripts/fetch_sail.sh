#!/usr/bin/env bash
# Install the Sail RISC-V model in $TOOLS_DIR/sail (default $HOME/tools/sail) from its pinned
# release. The archive and the program in it are checked against their sha256. An installation
# with the same program is left as it is.
#
# Usage: scripts/fetch_sail.sh        prints the path of the program on success
set -euo pipefail

SAIL_RELEASE="0.16"
SAIL_ARCHIVE_SHA256="f9bb8a32b8f3eddbdf69b3a29d96dff4ba1e77f45877165e0478418367da6bee"
SAIL_PROGRAM_SHA256="492e31878aa69c618298ee65909104fc4e35a43f088dcd8f85dd6e214159357d"
SAIL_URL="https://github.com/riscv/sail-riscv/releases/download/$SAIL_RELEASE/sail-riscv-Linux-x86_64.tar.gz"

TOOLS_DIR="${TOOLS_DIR:-$HOME/tools}"
DEST="$TOOLS_DIR/sail"

die() {
    echo "fetch_sail: $*" >&2
    exit 1
}

if [[ ! -e "$DEST" ]]; then
    mkdir -p "$TOOLS_DIR"
    work="$(mktemp -d "$TOOLS_DIR/tmp-sail.XXXXXX")"
    trap 'rm -r "$work"' EXIT
    curl --fail --silent --show-error --location --retry 3 --output "$work/sail.tgz" "$SAIL_URL" ||
        die "cannot download $SAIL_URL"
    echo "$SAIL_ARCHIVE_SHA256  $work/sail.tgz" | sha256sum --check --status || die "wrong checksum: $SAIL_URL"
    mkdir "$work/sail"
    tar -xzf "$work/sail.tgz" -C "$work/sail" --strip-components=1
    mv "$work/sail" "$DEST"
fi
echo "$SAIL_PROGRAM_SHA256  $DEST/bin/sail_riscv_sim" | sha256sum --check --status ||
    die "$DEST/bin/sail_riscv_sim is not the program of release $SAIL_RELEASE"
echo "$DEST/bin/sail_riscv_sim"

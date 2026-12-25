#!/usr/bin/env bash
# Install the Ruby gems of the ACT4 compliance framework in $TOOLS_DIR/act4-gems.
#
# Everything is downloaded first and checked against a sha256:
#   - the gems of the framework's Gemfile.lock, against the sha256 values in
#     that file, which is part of the pinned checkout (fetch_arch_test.sh);
#   - the four programs that the udb gem uses, against the values below. The
#     gem's own installer would download them without a fixed checksum.
# The gems are then installed from these files without network access: every
# connection goes to a proxy that does not exist. The udb installer finds the
# programs in place; if one is missing, it cannot download it and fails.
# Bundler comes from the lock file in the same way if this version is not installed.
#
# Usage: scripts/setup_act4_gems.sh        prints the gem folder on success
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source-path=SCRIPTDIR source=tool_env.sh
source "$SCRIPT_DIR/tool_env.sh"

# folder under act4-cache/udb, sha256, URL
UDB_RELEASES="https://github.com/riscv/riscv-unified-db/releases/download"
UDB_PROGRAMS="\
z3/z3-5.1.0/x64/libz3.so af5dc9bf8b58fd9d4f870356759c2a8681fa2791ad3896a90367401988027c53 $UDB_RELEASES/z3-5.1.0/libz3-x64.so
espresso/espresso-18f59c7/x64/espresso 26add5bb65251efd6c7a06e7b24aee03a78b73d0241f59241614067d70ec04a5 $UDB_RELEASES/espresso-18f59c7/espresso-x64
eqntott/eqntott-392759e/x64/eqntott 27ae742d4899f30f208029be9f002218bffecea5392f457eda0c9a9871af3c84 $UDB_RELEASES/eqntott-392759e/eqntott-x64
must/must-17fa9f9/x64/must 48d7acabc49b73e9250412b1ce2e5b660fb136e43829a6d0729014fc3effcc1b $UDB_RELEASES/must-17fa9f9/must-x64"

die() {
    echo "setup_act4_gems: $*" >&2
    exit 1
}

# fetch <sha256> <url> <file>: the file has this sha256 when this returns. A file
# that is already there is checked again, not downloaded.
fetch() {
    if [[ ! -e "$3" ]]; then
        mkdir -p "$(dirname "$3")"
        curl --fail --silent --show-error --location --retry 3 --output "$3.tmp" "$2" ||
            die "cannot download $2"
        echo "$1  $3.tmp" | sha256sum --check --status || {
            rm "$3.tmp"
            die "wrong checksum: $2"
        }
        mv "$3.tmp" "$3"
        echo "downloaded $2 sha256=$1" >&2
    fi
    echo "$1  $3" | sha256sum --check --status || die "wrong checksum: $3"
}

[[ "$(uname -m)" == x86_64 ]] || die "the pinned programs are for x86_64"

programs="$TOOLS_DIR/act4-cache/udb"
while read -r path sha256 url; do
    fetch "$sha256" "$url" "$programs/$path"
    chmod 755 "$programs/$path"
done <<<"$UDB_PROGRAMS"

src="$("$SCRIPT_DIR/fetch_arch_test.sh")"
lock="$src/framework/src/act/data/Gemfile.lock"

# Gems with a build for this platform are used in that build, as Bundler does.
gems="$(awk '
    /^CHECKSUMS$/ { on = 1; next }
    /^$/ { on = 0 }
    on && $1 != "bundler" {
        version = substr($2, 2, length($2) - 2)
        if (sub(/-x86_64-linux-gnu$/, "", version)) native[$1] = $3
        else if (version ~ /-(aarch64|arm|arm64|x86|x86_64)-/) next
        else plain[$1] = $3
        versions[$1] = version
    }
    END {
        for (g in versions) {
            file = g "-" versions[g] (g in native ? "-x86_64-linux-gnu" : "")
            sum = g in native ? native[g] : plain[g]
            sub(/^sha256=/, "", sum)
            print sum, file
        }
    }' "$lock" | LC_ALL=C sort -k2)"
[[ -n "$gems" ]] || die "no checksums in $lock"
while read -r sha256 file; do
    [[ "$sha256" =~ ^[0-9a-f]{64}$ ]] || die "no sha256 for $file in $lock"
    fetch "$sha256" "https://rubygems.org/downloads/$file.gem" "$TOOLS_DIR/act4-cache/gems/$file.gem"
done <<<"$gems"

# Bundler itself, on a machine that does not have the version of the lock file (CI).
read -r version sha256 < <(sed -n 's/^  bundler (\([0-9.]*\)) sha256=\([0-9a-f]\{64\}\)$/\1 \2/p' "$lock") ||
    die "no sha256 for bundler in $lock"
if ! gem list --installed --exact bundler --version "$version" >/dev/null; then
    file="$TOOLS_DIR/act4-cache/bundler-$version.gem"
    fetch "$sha256" "https://rubygems.org/downloads/bundler-$version.gem" "$file"
    gem install --local --user-install --no-document "$file" >&2
fi

act4_offline
bundle install --local >&2 || die "bundle install failed"
bundle check >&2 || die "the installed gems do not match $lock"
"$SCRIPT_DIR/fetch_arch_test.sh" >/dev/null # the checkout is still unchanged
echo "$TOOLS_DIR/act4-gems"

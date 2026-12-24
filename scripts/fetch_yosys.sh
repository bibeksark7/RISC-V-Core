#!/usr/bin/env bash
# Install Yosys, its slang reader and SymbiYosys into $TOOLS_DIR/oss-cad-suite from the
# pinned OSS CAD Suite release, for machines without the suite (CI).
#
# The archive is checked against its sha256. Only the files that Yosys and SymbiYosys
# (with its SMT engine and the Boolector solver) need are unpacked, about 170 MB
# instead of 2.5 GB, so this is not a complete suite: the RELEASE_TAG file says which
# release the files come from. A complete installation of the same release is left as
# it is.
#
# Usage: scripts/fetch_yosys.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source-path=SCRIPTDIR source=tool_env.sh
source "$SCRIPT_DIR/tool_env.sh"

SUITE_RELEASE="2026-11-01"
SUITE_SHA256="c61fb5b91c72ecb1f2a61b166d65fd387d5ad51b12476078e96ef8db1c6f37a3"
SUITE_URL="https://github.com/YosysHQ/oss-cad-suite-build/releases/download/$SUITE_RELEASE/oss-cad-suite-linux-x64-${SUITE_RELEASE//-/}.tgz"
DEST="$TOOLS_DIR/oss-cad-suite"

die() {
    echo "fetch_yosys: $*" >&2
    exit 1
}

# yosys_works <suite folder>: read a module with the slang reader and synthesize it, which
# needs the plugin, the cell library and yosys-abc.
yosys_works() {
    local dir rc=0
    dir="$(mktemp -d)"
    echo 'module t (input logic a, b, output logic y); assign y = a & b; endmodule' >"$dir/t.sv"
    "$1/bin/yosys" -q -m slang -p "read_slang --top t $dir/t.sv; synth -top t; check -assert" || rc=1
    rm -r "$dir"
    return "$rc"
}

# sby_works <suite folder>: prove a true assertion, and find the input that breaks a
# false one.
sby_works() {
    local dir rc=0 limit want
    dir="$(mktemp -d)"
    for limit in 2 1; do
        want="$([[ "$limit" == 2 ]] && echo PASS || echo FAIL)"
        cat >"$dir/limit$limit.sby" <<EOF
[options]
mode bmc
depth 5
[engines]
smtbmc boolector
[script]
read -formal t.sv
prep -top t
[file t.sv]
module t (input clk, input a);
    reg [1:0] n = 0;
    always @(posedge clk) n <= n + (a && n < 2);
    always @* assert (n <= $limit);
endmodule
EOF
        "$1/bin/sby" -f -d "$dir/limit$limit" "$dir/limit$limit.sby" >"$dir/log" 2>&1 || true
        grep -q "^$want " "$dir/limit$limit/status" || {
            cat "$dir/log" >&2
            rc=1
        }
    done
    rm -r "$dir"
    return "$rc"
}

if [[ -e "$DEST" ]]; then
    release="$(cat "$DEST/RELEASE_TAG")" || die "$DEST exists but has no RELEASE_TAG"
    [[ "$release" == "$SUITE_RELEASE" ]] || die "$DEST is release $release, not $SUITE_RELEASE"
    yosys_works "$DEST" || die "the Yosys in $DEST does not work"
    sby_works "$DEST" || die "the SymbiYosys in $DEST does not work"
    echo "Yosys of OSS CAD Suite $SUITE_RELEASE already installed: $("$DEST/bin/yosys" -V)"
    exit 0
fi

mkdir -p "$TOOLS_DIR"
work="$(mktemp -d "$TOOLS_DIR/tmp-yosys.XXXXXX")"
trap 'rm -r "$work"' EXIT
curl --fail --silent --show-error --location --retry 3 --output "$work/suite.tgz" "$SUITE_URL"
echo "$SUITE_SHA256  $work/suite.tgz" | sha256sum --check --quiet || die "wrong checksum"
# The standard library of Python without its tests, and of the installed packages only
# click, which SymbiYosys uses.
tar -xzf "$work/suite.tgz" -C "$work" --wildcards --no-wildcards-match-slash \
    --exclude='oss-cad-suite/lib/python3.11/'{test,idlelib,unittest,distutils,__pycache__,'site-packages/[!c]*','site-packages/c[!l]*'} \
    'oss-cad-suite/VERSION' \
    'oss-cad-suite/bin/yosys' 'oss-cad-suite/bin/yosys-abc' \
    'oss-cad-suite/libexec/yosys' 'oss-cad-suite/libexec/yosys-abc' \
    'oss-cad-suite/share/yosys/*.v' 'oss-cad-suite/share/yosys/plugins/slang.so' \
    'oss-cad-suite/lib/ld-linux-x86-64.so.*' \
    'oss-cad-suite/lib/lib'{c,m,ffi,gcc_s,readline,'stdc++','tcl8.6',tinfo,z,dl,pthread}'.so*' \
    'oss-cad-suite/bin/'{sby,yosys-smtbmc,yosys-witness,boolector,tabbypy3} \
    'oss-cad-suite/libexec/'{sby,yosys-smtbmc,yosys-witness,python3.11} \
    'oss-cad-suite/share/yosys/python3/*.py' 'oss-cad-suite/lib/python3.11' \
    'oss-cad-suite/lib/libpython3.11.so*' \
    'oss-cad-suite/lib/yosys-abc' 'oss-cad-suite/lib/tcl8.6/*.tcl' || die "cannot unpack the archive"
# The archive does not name its release; the checksum above identifies it.
echo "$SUITE_RELEASE" >"$work/oss-cad-suite/RELEASE_TAG"
yosys_works "$work/oss-cad-suite" || die "the unpacked Yosys does not work"
sby_works "$work/oss-cad-suite" || die "the unpacked SymbiYosys does not work"
mv "$work/oss-cad-suite" "$DEST"
echo "installed: $("$DEST/bin/yosys" -V)"

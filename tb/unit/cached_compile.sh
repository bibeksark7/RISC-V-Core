#!/usr/bin/env bash
# Runs the compile command given as arguments, as Verilator's OBJCACHE.
#
# Verilator's runtime library (verilated*.cpp) takes most of the time of a
# block test build and is the same for every block. Its objects are kept in
# UNIT_OBJECT_CACHE under a hash of the whole command, the compiler version and
# the runtime's sources, so an object is reused only if compiling again would
# give the same one. Every other file is compiled normally.
set -euo pipefail

source_file="${*: -1}"
name="$(basename "$source_file" .cpp)"
if [[ "$name" != verilated* || " $* " != *" -c -o $name.o "* ]]; then
    exec "$@"
fi

key="$({
    printf '%s\n' "$@"
    "$1" --version
    cat "$(dirname "$source_file")"/*.{h,cpp}
} | sha256sum | cut -d' ' -f1)"
kept="$UNIT_OBJECT_CACHE/$name-$key"

if [[ ! -f "$kept.o" ]]; then
    "$@"
    mkdir -p "$UNIT_OBJECT_CACHE"
    # Complete files appear under their final name only: another build may be
    # reading the cache.
    for ext in d o; do
        cp "$name.$ext" "$kept.$ext.$$"
        mv "$kept.$ext.$$" "$kept.$ext"
    done
else
    cp "$kept.d" "$name.d"
    cp "$kept.o" "$name.o"
fi

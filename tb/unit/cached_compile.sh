#!/usr/bin/env bash
# Runs the compile command given as arguments, as Verilator's OBJCACHE.
#
# Verilator's runtime library (verilated*.cpp) takes most of the time of a
# block test build and is the same for every block. The harness's main.cpp is the
# same for every build of a core with the same ports, such as the mutants of
# tb/harness/tests. Their objects are kept in UNIT_OBJECT_CACHE under a hash of the
# whole command, the compiler version and the source text after preprocessing,
# which includes every header, so an object is reused only if compiling again
# would give the same one. Every other file is compiled normally.
set -euo pipefail

source_file="${*: -1}"
name="$(basename "$source_file" .cpp)"
if [[ "$name" != verilated* && "$name" != main ]] || [[ " $* " != *" -c -o $name.o "* ]]; then
    exec "$@"
fi

# The same command without the output and dependency files.
preprocess=()
for arg in "$@"; do
    case "$arg" in
    -c | -o | "$name.o" | -MMD | -MP) ;;
    *) preprocess+=("$arg") ;;
    esac
done
# In an assignment of its own, so that a preprocessor error stops the script.
text="$("${preprocess[@]}" -E -P | sha256sum)"
key="$({
    printf '%s\n' "$@"
    "$1" --version
    echo "$text"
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

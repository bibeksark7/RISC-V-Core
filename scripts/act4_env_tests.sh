# shellcheck shell=bash
# Test of setup_act4_env.sh: it installs no Python package whose file differs from the
# recorded sha256, and no incomplete list of packages. Sourced by checkpoint.sh.

# act4_env_attempt <folder> <case>: run a copy of the script in an empty tools folder, with
# one thing wrong. Prints what went wrong if the script does not refuse it.
act4_env_attempt() {
    local dir="$1/$2" zeros out status=0 lock message="DO NOT MATCH THE HASHES"
    zeros="$(printf '0%.0s' {1..64})"
    lock="$TOOLS_DIR/src/riscv-arch-test/uv.lock"
    mkdir -p "$dir/scripts" "$dir/checkout"
    cp "$SCRIPT_DIR"/{setup_act4_env.sh,uvlock_requirements.py} "$dir/scripts/"
    # Instead of the pinned checkout: a folder with only the changed lock file.
    printf '#!/bin/sh\necho "%s"\n' "$dir/checkout" >"$dir/scripts/fetch_arch_test.sh"
    chmod +x "$dir/scripts/fetch_arch_test.sh"
    cp "$lock" "$dir/checkout/uv.lock"
    case "$2" in
    wrong_uv_build) sed -i "s/--hash=sha256:[0-9a-f]*/--hash=sha256:$zeros/" "$dir/scripts/setup_act4_env.sh" ;;
    wrong_package) sed -i "/shellingham-.*\.whl/s/sha256:[0-9a-f]*/sha256:$zeros/" "$dir/checkout/uv.lock" ;;
    no_wheel)
        sed -i '/shellingham-.*\.whl/d' "$dir/checkout/uv.lock"
        message="no wheels with a sha256 for shellingham"
        ;;
    esac
    out="$(TOOLS_DIR="$dir/tools" "$dir/scripts/setup_act4_env.sh" 2>&1)" || status=$?
    if [[ "$status" -eq 0 || -e "$dir/tools/act4-venv/requirements.txt" ]] || ! grep -q "$message" <<<"$out"; then
        echo "$2: not refused (exit status $status)"
        echo "$out"
        return 1
    fi
    echo "$2: exit status $status, $(grep -o -m 1 "$message" <<<"$out")"
}

act4_env_checksum_checked() {
    local dir rc=0 name running=0
    dir="$(mktemp -d)"
    for name in wrong_uv_build wrong_package no_wheel; do
        # Two at a time.
        if [[ "$running" -eq 2 ]]; then
            wait -n || rc=1
            running=1
        fi
        act4_env_attempt "$dir" "$name" &
        running=$((running + 1))
    done
    while [[ "$running" -gt 0 ]]; do
        wait -n || rc=1
        running=$((running - 1))
    done
    rm -r "$dir"
    return "$rc"
}

# shellcheck shell=bash
# Tests of setup_act4_gems.sh: the udb gem never downloads a program itself.
# Sourced by checkpoint.sh, which defines stub_command (git_failure_tests.sh).
#
# They run the gem's real installer, on its own and into a temporary folder,
# with the environment of act4_offline. The folder of programs is a copy made of
# links, from which one can be left out.

# act4_programs: the program files, relative to the folder of the udb gem.
act4_programs() {
    find "$TOOLS_DIR/act4-cache/udb" -type f -printf '%P\n' | LC_ALL=C sort
}

# act4_program_copy <folder> <program to leave out, or none>
act4_program_copy() {
    local p
    while IFS= read -r p; do
        [[ "$p" == "$2" ]] && continue
        mkdir -p "$1/udb/$(dirname "$p")"
        ln -s "$TOOLS_DIR/act4-cache/udb/$p" "$1/udb/$p"
    done < <(act4_programs)
}

# act4_udb_install <folder>: run the installer of the udb gem.
act4_udb_install() (
    act4_offline
    XDG_CACHE_HOME="$1" gem install --local --ignore-dependencies --no-document --install-dir "$1/gems" \
        "$TOOLS_DIR"/act4-cache/gems/udb-[0-9]*.gem
    status=$?
    cat "$1"/gems/extensions/*/*/udb-*/gem_make.out
    return "$status"
)

# act4_udb_runs <folder> <program name>: make the installed gem load z3, or ask it for
# one of the other programs, as it does when it needs one.
act4_udb_runs() (
    act4_offline
    # shellcheck disable=SC2016 # Ruby expands these
    XDG_CACHE_HOME="$1" bundle exec ruby -e 'require "sorbet-runtime"; name = ARGV[0]
        if name == "libz3.so"
            require "udb/z3_loader"; Udb::Z3Loader.ensure_z3_loaded; exit
        end
        require "udb/dep_paths"
        puts Udb::DepDownloader.binary(name, Udb.const_get("#{name.upcase}_VERSION"))' "$2"
)

# act4_gems_offline: with the four programs in place the installer succeeds and
# downloads nothing; with any one missing it fails and the program is still missing.
act4_gems_offline() {
    local dir p out rc=0 status count=0
    dir="$(mktemp -d)"
    mkdir "$dir/all"
    act4_program_copy "$dir/all" none
    if ! out="$(act4_udb_install "$dir/all" 2>&1)" || grep -qi 'downloading' <<<"$out"; then
        echo "all programs in place: the installer failed or downloaded something"
        echo "$out"
        rc=1
    else
        echo "all programs in place: installed, nothing downloaded"
    fi
    while IFS= read -r p; do
        count=$((count + 1))
        mkdir "$dir/$count"
        act4_program_copy "$dir/$count" "$p"
        status=0
        out="$(act4_udb_install "$dir/$count" 2>&1)" || status=$?
        echo "installer without $p: exit status $status, $(grep -o 'Failed to open TCP connection to 127.0.0.1:9' <<<"$out" | head -n 1)"
        [[ "$status" -ne 0 && ! -e "$dir/$count/udb/$p" ]] || rc=1
        grep -q 'Failed to open TCP connection to 127.0.0.1:9' <<<"$out" || rc=1
        status=0
        out="$(act4_udb_runs "$dir/$count" "$(basename "$p")" 2>&1)" || status=$?
        echo "gem at run time without $p: exit status $status"
        [[ "$status" -ne 0 && ! -e "$dir/$count/udb/$p" ]] || rc=1
        # z3 is a library, which the gem only looks for in the folder.
        grep -Eq "download failed|Could not open library '$dir/$count/udb/$p'" <<<"$out" || rc=1
        act4_udb_runs "$dir/all" "$(basename "$p")" >/dev/null || rc=1
    done < <(act4_programs)
    rm -r "$dir"
    [[ "$count" -eq 4 ]] || {
        echo "$count programs, expected 4"
        rc=1
    }
    return "$rc"
}

# act4_checksum_checked: a download with the wrong checksum is rejected and
# removed. A stub curl writes a junk file (no network).
act4_checksum_checked() {
    local dir rc=0 out status=0
    dir="$(mktemp -d)"
    # shellcheck disable=SC2016 # the stub expands these, not this script
    stub_command "$dir/curl" 'while [[ "$1" != --output ]]; do shift; done; echo junk >"$2"; echo "stub curl: wrote junk"'
    out="$(TOOLS_DIR="$dir/tools" PATH="$dir:$PATH" "$SCRIPT_DIR/setup_act4_gems.sh" 2>&1)" || status=$?
    echo "$out"
    echo "exit status $status; files left: $(find "$dir/tools" -type f | wc -l)"
    [[ "$status" -eq 1 ]] || rc=1
    grep -q "stub curl: wrote junk" <<<"$out" || rc=1
    grep -q "setup_act4_gems: wrong checksum" <<<"$out" || rc=1
    [[ "$(find "$dir/tools" -type f | wc -l)" -eq 0 ]] || rc=1
    rm -r "$dir"
    return "$rc"
}

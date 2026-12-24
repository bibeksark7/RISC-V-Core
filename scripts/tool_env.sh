# shellcheck shell=bash
# Shared tool setup, sourced by the other scripts.
#
# Tools installed outside the repository live under $TOOLS_DIR (default
# $HOME/tools). Spike and Sail have no system copies, so they are added in
# front. The OSS CAD Suite is added last so that it never shadows system
# tools (for example, the system Icarus Verilog stays the default).

TOOLS_DIR="${TOOLS_DIR:-$HOME/tools}"
export TOOLS_DIR

# The pinned Verilator build (scripts/build_verilator.sh) comes first, so it
# shadows the one in the OSS CAD Suite.
PATH="$TOOLS_DIR/verilator/bin:$TOOLS_DIR/spike/bin:$TOOLS_DIR/sail/bin:$PATH:$TOOLS_DIR/oss-cad-suite/bin"
if command -v ruby >/dev/null 2>&1; then
    # Bundler is installed per user (gem install --user-install).
    PATH="$PATH:$(ruby -e 'print Gem.user_dir')/bin"
fi
export PATH

# Project Python environment (requirements-dev.txt) and the separate ACT4
# environment created by setup_act4_env.sh.
PROJECT_VENV="${PROJECT_VENV:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)/.venv}"
# Used by the scripts that source this file, which shellcheck cannot see when
# it checks this file on its own.
# shellcheck disable=SC2034
ACT4_VENV="$TOOLS_DIR/act4-venv"

# act4_offline: environment for Bundler and the ACT4 framework. The gems and the
# programs of the udb gem come from the folders that setup_act4_gems.sh fills,
# the lock file cannot change, and no download is possible: udb would otherwise
# replace a missing program with one that nobody has checked.
act4_offline() {
    export XDG_CACHE_HOME="$TOOLS_DIR/act4-cache"
    export BUNDLE_GEMFILE="$TOOLS_DIR/src/riscv-arch-test/framework/src/act/data/Gemfile"
    export BUNDLE_APP_CONFIG="$TOOLS_DIR/act4-cache/bundle"
    export BUNDLE_USER_HOME="$TOOLS_DIR/act4-cache/bundle"
    export BUNDLE_CACHE_PATH="$TOOLS_DIR/act4-cache/gems"
    export BUNDLE_PATH="$TOOLS_DIR/act4-gems"
    export BUNDLE_FROZEN=true
    export http_proxy="http://127.0.0.1:9" https_proxy="http://127.0.0.1:9"
    export HTTP_PROXY="$http_proxy" HTTPS_PROXY="$https_proxy"
    unset no_proxy NO_PROXY
}

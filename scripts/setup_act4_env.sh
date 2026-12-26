#!/usr/bin/env bash
# Create the Python environment for the ACT4 compliance framework.
#
# The environment lives outside the repository in $TOOLS_DIR/act4-venv (default
# $HOME/tools) and is separate from requirements.txt: it only generates the
# compliance test ELFs, it is not part of the project's own Python code.
#
# Every package is a wheel with an exact version and a sha256, and pip refuses
# any other file. Versions and hashes come from the uv.lock file in the pinned
# riscv-arch-test checkout (see fetch_arch_test.sh). The one package that the lock
# file does not have is uv-build, which builds the framework's own three packages;
# its version and hash are below. These three come from the checkout and are
# installed without network access.
#
# An environment that was made in any other way is replaced. Re-running is safe.
#
# Usage: scripts/setup_act4_env.sh        prints the environment path on success
set -euo pipefail

# The wheel for Linux on x86_64.
UV_BUILD="uv-build==0.13.10 --hash=sha256:cb1d63c6b2320ff01f25132f2d8f853c477a16253fee376518ef930873d94986"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
TOOLS_DIR="${TOOLS_DIR:-$HOME/tools}"
PYTHON="${PYTHON:-python3}"
VENV="$TOOLS_DIR/act4-venv"

src="$(TOOLS_DIR="$TOOLS_DIR" "$SCRIPT_DIR/fetch_arch_test.sh")"

# The environment keeps the list that it was made from. It is written last, so an
# environment whose installation failed is made again.
wanted="$(mktemp)"
trap 'rm -f "$wanted"' EXIT
"$PYTHON" -I "$SCRIPT_DIR/uvlock_requirements.py" "$src/uv.lock" >"$wanted"
echo "$UV_BUILD" >>"$wanted"
if ! cmp -s "$wanted" "$VENV/requirements.txt"; then
    "$PYTHON" -m venv --clear "$VENV"
    # --no-deps: the list is complete, and "pip check" below confirms it.
    "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check \
        --require-hashes --only-binary :all: --no-deps -r "$wanted" || {
        echo "setup_act4_env: cannot install the packages of the lock file" >&2
        exit 1
    }
    PATH="$VENV/bin:$PATH" "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check \
        --no-index --no-deps --no-build-isolation \
        -e "$src/framework" -e "$src/generators/testgen" -e "$src/generators/coverage"
    cp "$wanted" "$VENV/requirements.txt"
fi
"$VENV/bin/python" -m pip check --disable-pip-version-check >/dev/null

echo "$VENV"

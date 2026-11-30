#!/usr/bin/env bash
# Create the Python environment for the ACT4 compliance framework.
#
# The environment lives outside the repository in $TOOLS_DIR/act4-venv (default
# $HOME/tools) and is separate from requirements.txt: it only generates the
# compliance test ELFs, it is not part of the project's own Python code.
#
# Versions are exact. They come from the uv.lock file in the pinned
# riscv-arch-test checkout (see fetch_arch_test.sh), plus a pinned version of
# the uv-build backend that the ACT4 packages build with. Re-running is safe.
#
# Usage: scripts/setup_act4_env.sh        prints the environment path on success
set -euo pipefail

UV_BUILD_VERSION="0.13.10"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
TOOLS_DIR="${TOOLS_DIR:-$HOME/tools}"
PYTHON="${PYTHON:-python3}"
VENV="$TOOLS_DIR/act4-venv"

src="$(TOOLS_DIR="$TOOLS_DIR" "$SCRIPT_DIR/fetch_arch_test.sh")"

if [[ ! -x "$VENV/bin/python" ]]; then
    "$PYTHON" -m venv "$VENV"
fi

constraints="$VENV/constraints.txt"
{
    "$VENV/bin/python" -I "$SCRIPT_DIR/uvlock_constraints.py" "$src/uv.lock"
    echo "uv-build==$UV_BUILD_VERSION"
} >"$constraints.tmp"
mv "$constraints.tmp" "$constraints"

# PIP_CONSTRAINT also reaches the isolated build environments, so the build
# backend is pinned too.
PIP_CONSTRAINT="$constraints" "$VENV/bin/python" -m pip install --quiet \
    --disable-pip-version-check \
    -e "$src/framework" -e "$src/generators/testgen" -e "$src/generators/coverage"
"$VENV/bin/python" -m pip check --disable-pip-version-check >/dev/null

echo "$VENV"

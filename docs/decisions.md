# Design and process decisions

Each entry records the decision, the alternatives considered, and the engineering reason.
Entries are numbered in the order they were made and are never renumbered.

---

## D-001: Compliance suite runs through the ACT4 framework with Sail 0.16

**Decision.** Architectural compliance uses riscv-arch-test on its current `act4` line, driven by
the ACT4 framework, with the Sail RISC-V model 0.16 computing the expected results. The tests
are built as self-checking ELF files and run on the core with the project's own harness.

**Alternatives.**
- *riscv-arch-test 3.10.0 with RISCOF 1.25.3.* This is the older flow. Upstream marks RISCOF as
  deprecated, and the 3.x tests live on a maintenance branch. RISCOF 1.25.3 installs on Python
  3.14 but pins GitPython 3.1.17 (a yanked release) and PyYAML 5.2, and it was never shown to
  run tests on 3.14. It would also need an older Sail build that its Sail plugin supports.
- *ACT4 at release tag 4.1.0.* A tagged release, but it targets Sail 0.13.1, three Sail
  releases behind.

**Reason.** ACT4 is the maintained, official flow, and it selects tests from a configuration
file that describes exactly what the core implements (RV32IM, Zicsr, Zifencei, machine mode,
misaligned-access behavior). Because ACT4 produces self-checking ELFs, the same test binaries
run unchanged on the in-order core, the out-of-order core, and Spike, which fits the rule that
every test runs on every core version. The cost is extra tooling (Ruby, Bundler and the
riscv-unified-db gems, plus ACT4's Python packages). That tooling only generates test binaries,
so it is installed in its own environment outside the project's Python requirements.

---

## D-002: Exact Python pins, split into CI and developer files

**Decision.** `requirements.txt` pins every package CI installs, including indirect
dependencies, to an exact version. `requirements-dev.txt` includes it and adds
developer-only packages.

**Alternatives.** Top-level pins only; a lock tool such as uv or pip-tools.

**Reason.** Full exact pins make CI and local runs install the identical set without adding a
lock tool. A fresh virtual environment was checked to install exactly this set with a clean
`pip check`.

---

## D-003: CI actions pinned by commit SHA

**Decision.** Every third-party GitHub Action is referenced by full commit SHA, with the release
tag as a comment.

**Alternatives.** Referencing actions by tag (`@v7`).

**Reason.** Tags can be moved; a SHA cannot. Pinning keeps CI reproducible and stops an
upstream change from silently altering what runs.

---

## D-004: Third-party suites pinned as git submodules

**Decision.** riscv-tests and riscv-formal are git submodules under `third_party/`, each pinned
to a specific upstream commit.

**Alternatives.** Copying the sources into the repository; downloading them in scripts.

**Reason.** Submodules record the exact upstream version in the repository history, keep
upstream licensing and history separate from this project, and make updates an explicit,
reviewable change.

---

## D-005: Spike built from source at a pinned commit, outside the repository

**Decision.** Spike (`riscv-isa-sim`) is built from a recorded upstream commit and installed
under `$HOME/tools/spike`. The commit and `spike --help` version line are recorded in the tool
version report.

**Alternatives.** A distribution package; a submodule built inside the repository.

**Reason.** The co-simulation harness links Spike's libraries, so the exact Spike version must be
known and stable. No distribution ships a current build. Keeping the build outside the
repository avoids committing build outputs, and the recorded commit makes it reproducible.

---

## D-006: Bare-metal hello-world through HTIF

**Decision.** The Phase 0 smoke test is a bare-metal RV32IM program with its own startup code
and linker script. It prints and exits through the HTIF `tohost`/`fromhost` interface.

**Alternatives.** Running under the RISC-V proxy kernel (`pk`).

**Reason.** The project's firmware is bare-metal, so the smoke test exercises the same startup
code, linker script and toolchain flags the later tests use. It also avoids building and pinning
another tool.

---

## D-007: riscv-arch-test fetched by a script at a pinned commit, not a submodule

**Decision.** A committed script clones riscv-arch-test at a recorded `act4` commit into a tools
folder outside the repository, checks that the checkout matches the recorded hash, and the
ACT4-generated ELFs are built from there.

**Alternatives.** A submodule under `third_party/` (as for riscv-tests and riscv-formal); the
4.0.0 or 4.1.0 release tags.

**Reason.** Sail 0.16 support exists only on an untagged `act4` commit, so the pin is a commit
hash in any case. Unlike riscv-tests, the arch-test sources are never compiled into the
harness: they are a generator, with their own nested submodule, Ruby gems and Python
environment. Keeping that whole tree next to the other generator tooling, outside the
repository, keeps the project tree small. The recorded hash makes it as reproducible as a
submodule.

---

## D-008: ACT4 Python environment pinned from the upstream lock file

**Decision.** ACT4's Python packages are installed with pip into their own virtual environment
under `$HOME/tools/act4-venv`. Exact versions come from the `uv.lock` file in the pinned
riscv-arch-test checkout, converted to a pip constraints file, plus an exact pin for the
`uv-build` backend the packages build with.

**Alternatives.** Installing `uv` (or `mise`) and running `uv sync`, as upstream recommends;
adding ACT4's packages to the project's `requirements.txt`; installing without constraints.

**Reason.** The lock file is part of the pinned commit, so the environment is reproducible from
the commit hash alone, and it changes only when the pin changes. Plain pip avoids adding a new
tool. A separate environment keeps the generator's dependencies out of the project's CI
environment, where none of them is needed. Without constraints, pip would resolve the open
ranges in ACT4's package metadata (for example `pydantic>=2.12.5`) to whatever is newest on the
day of installation.

---

## D-009: Tool version report regenerated and compared at each checkpoint

**Decision.** `scripts/tool_versions.sh` prints the version of every tool and package the
project depends on, and the committed copy lives in `reports/tool_versions.txt`. The output
contains no dates and no absolute paths. The checkpoint regenerates it and fails if it differs
from the committed copy or if any required tool is missing.

**Alternatives.** A report with a timestamp and the machine's paths; checking only that tools
exist.

**Reason.** A deterministic report can be compared byte for byte, so any tool upgrade shows up
as a reviewable diff instead of going unnoticed. Without dates or paths, the report only
changes when a version actually changes.

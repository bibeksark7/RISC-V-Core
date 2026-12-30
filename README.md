# RISC-V-Core

A RISC-V processor in SystemVerilog, built and verified in steps. The goal is a 2-wide out-of-order
core. **What exists today is the first step: a 5-stage in-order RV32IM core, complete and verified in
simulation and with formal checks.** The out-of-order core is specified but not built.

## The in-order core

- **ISA:** RV32I, M, Zicsr and Zifencei, machine mode only.
- **Pipeline:** IF, ID, EX, MEM, WB, with full forwarding, a load-use stall, branches predicted not
  taken, a pipelined multiplier and an iterative divider.
- **Traps:** precise exceptions for illegal instructions, misaligned addresses, access faults, ECALL
  and EBREAK.
- **Counters:** `mcycle`, `minstret` and six custom counters for stalls and flushes.
- **Memory:** one instruction port and one data port with valid/ready handshakes, any latency.
- **RVFI:** every retired instruction is reported on a RISC-V Formal Interface port, which both the
  simulation and the formal checks use.

```mermaid
flowchart LR
    IF["IF: PC, fetch"] --> ID["ID: decode, registers"]
    ID --> EX["EX: ALU, branches, mul/div"]
    EX --> MEM["MEM: commit, traps, CSRs, data request"]
    MEM --> WB["WB: load data, register write, RVFI"]
    MEM -. forward .-> EX
    WB -. forward .-> EX
    EX -. redirect .-> IF
    MEM -. redirect .-> IF
```

[docs/spec.md](docs/spec.md) is the full specification. Its sections 8 and 9 describe later steps that
are not built.

## Status

| Part | State |
|---|---|
| In-order RV32IM core | done and verified |
| Interrupts | planned. The inputs exist but are unused, and WFI does nothing |
| System on chip for the DE10-Lite | the core with 128 KiB of RAM and a UART. In simulation the timed part of every benchmark takes the same cycles on it as on the core alone ([report](reports/soc_inorder.txt)) |
| FPGA build | Quartus closes timing at 40 MHz on the MAX 10 of the DE10-Lite ([report](reports/fpga_de10lite.txt)). The core has not run on hardware |
| Benchmarks | CoreMark, Dhrystone and Embench run in simulation, with a memory model that answers in one cycle ([report](reports/benchmarks_inorder.txt)) |
| Clock frequency and area | for that FPGA: the system has 6,657 logic elements and 128 blocks of RAM, and 1.992 ns are left at 40 MHz. The core with registers on its ports meets 50 MHz ([report](reports/fpga_core_trial.txt)) |
| Out-of-order, 2-wide core | planned. Specified in `docs/spec.md`, no RTL yet |
| Branch prediction, caches, supervisor mode | planned |

## Verification

The harness runs each program on the core and on Spike, a RISC-V reference simulator, in lockstep.
After every instruction it compares the PC, the instruction, the registers it reads and writes, the
memory access, the CSRs and the trap, and stops at the first difference. Programs run with three kinds
of memory delays.

| Method | Result | Report |
|---|---|---|
| riscv-tests | All 63 tests that apply to the core pass, in 567 runs. 3 of the 66 tests in the suites need features that it does not have. | [core_programs.txt](reports/core_programs.txt), [riscv_tests_spike.txt](reports/riscv_tests_spike.txt) |
| Directed programs | 13 programs pass, in 117 runs. | [core_programs.txt](reports/core_programs.txt) |
| Random programs | 270 programs pass, with 11,902,884 retired instructions compared with Spike. | [random_inorder.txt](reports/random_inorder.txt) |
| Compliance (riscv-arch-test, ACT4) | All 85 tests built for this configuration pass with each kind of delays. Their expected values come from the Sail model. | [act4_inorder.txt](reports/act4_inorder.txt) |
| riscv-formal | 92 checks pass, and each one is shown to fail on a core with a deliberate error. | [formal_inorder.txt](reports/formal_inorder.txt) |
| Functional coverage | 1,468 of 1,468 bins hit by random programs alone. 12 more bins are excluded, each with a reason. | [coverage_inorder.txt](reports/coverage_inorder.txt) |
| Line coverage | 385 of 393 points (97.9%). The other 8 run too, but Verilator cannot count them; the report explains each. | [code_coverage_inorder.txt](reports/code_coverage_inorder.txt) |
| Toggle coverage | 19,327 of 20,352 points (94.9%). Measured without a goal. | [code_coverage_inorder.txt](reports/code_coverage_inorder.txt) |
| Mutation testing | Of 95 deliberate errors in the RTL, tests find 92. The other 3 do not change what the core does; the report has the argument for each. | [mutation_inorder.txt](reports/mutation_inorder.txt) |

There are also cocotb unit tests for the blocks and for the system on chip, assertions that run in every
simulation, and lint and synthesis checks of every module.

What these results do not say:

- The formal checks are bounded: they hold for all inputs up to the depth given in the report. They
  replace multiply and divide by simpler operations, as riscv-formal provides, so the arithmetic of the
  real unit is checked by simulation only.
- A few values cannot come from Spike, such as the cycle counter. The harness copies them from the core,
  logs each copy, and programs that check themselves test them instead.

Each report of the core names the git tree of the RTL that it was made from.
[docs/verification_plan.md](docs/verification_plan.md) lists every feature with its test, and
[docs/bug_log.md](docs/bug_log.md) the bugs found, with cause and fix.

## Setup

The reports were made on Ubuntu 26.04, x86-64, with Python 3.14. The scripts install the pinned tools in
`~/tools`, or in `$TOOLS_DIR` if it is set. Spike and Verilator are built from source.

```sh
git clone --recurse-submodules https://github.com/bibeksark7/RISC-V-Core.git
cd RISC-V-Core

sudo apt-get install build-essential git curl gh python3-venv shellcheck iverilog \
    gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf picolibc-riscv64-unknown-elf \
    device-tree-compiler libboost-regex-dev libboost-system-dev \
    autoconf flex bison libfl2 libfl-dev zlib1g-dev help2man \
    ruby ruby-dev libgmp-dev

python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt

scripts/build_verilator.sh      # Verilator
scripts/build_spike.sh          # Spike
scripts/fetch_yosys.sh          # Yosys, SymbiYosys and Boolector
scripts/fetch_sail.sh           # Sail model, for the compliance tests
scripts/setup_act4_env.sh       # riscv-arch-test and its Python packages
scripts/setup_act4_gems.sh      # its Ruby gems
```

## Running the checks

```sh
scripts/checkpoint.sh 3
```

This runs every check of the in-order core with at most two jobs, prints PASS or FAIL for each, and makes
the reports again to compare them with the committed ones. Before you run it:

- The working tree must be clean.
- Two checks ask GitHub whether the CI runs of the current commit passed. They need `gh auth login` and a
  commit that has such runs.
- One check compares all tool versions with [reports/tool_versions.txt](reports/tool_versions.txt). It
  fails if your distribution has other versions.
- The formal checks are not repeated. It only checks that their report belongs to the current sources. To
  run them, use the command below; the committed report took 2,464 seconds with two jobs.

Single parts:

```sh
source .venv/bin/activate
source scripts/tool_env.sh

scripts/unit_tests.sh                  # unit tests of the blocks
python scripts/check_rtl.py            # lint and synthesis checks
make -C tb/harness                     # build the simulator
python scripts/core_programs.py        # riscv-tests and directed programs
python scripts/random_programs.py      # random programs
python scripts/coverage.py             # functional coverage
python scripts/code_coverage.py        # line and toggle coverage
python scripts/mutation.py             # mutation testing
python scripts/formal_checks.py        # riscv-formal
scripts/build_act4_tests.sh            # build the compliance tests
python scripts/act4_compliance.py      # run them
python scripts/benchmarks.py           # CoreMark, Dhrystone, Embench
make -C tb/soc                         # build the simulation of the system on chip
python scripts/soc_programs.py         # the same benchmarks on it
python scripts/fpga_build.py           # FPGA build; needs Quartus Prime Lite on Windows
```

## Repository map

| Folder | Content |
|---|---|
| `rtl/common` | blocks for every core version: ALU, decoder, multiply/divide unit and others |
| `rtl/inorder` | the in-order core: pipeline, fetch unit, register file, RVFI port |
| `rtl/priv` | CSRs, trap state and counters |
| `rtl/soc` | system on chip for the DE10-Lite: RAM, UART, board outputs, pins |
| `tb/harness` | simulation harness: memory models, program loader, lockstep comparison with Spike |
| `tb/unit` | cocotb unit tests |
| `tb/sva` | assertions |
| `tb/random` | random program generator and its seeds |
| `tb/formal` | riscv-formal setup |
| `tb/act4` | compliance test setup |
| `tb/cov`, `tb/mutation` | coverage model, deliberate errors |
| `tb/benchmarks` | tests of the benchmark runner |
| `tb/soc` | simulation of the system on chip and its tests |
| `tb/fpga` | tests of the FPGA report |
| `fpga` | pins, constraints and Quartus scripts |
| `tb/wave` | waveform of a program, for looking at the pipeline ([notes](docs/waveform_notes.md)) |
| `sw` | startup code, hello-world, directed programs, build of riscv-tests, benchmark ports, programs for the system on chip |
| `scripts` | tool setup, test runners, checkpoint |
| `reports` | results, made by the scripts |
| `docs` | specification, verification plan, decisions, bug log, notes for waveforms and diagrams |
| `third_party` | submodules |

## Licenses

This project is under the [MIT license](LICENSE). It uses the following, which keep their own licenses.

| Submodule | License |
|---|---|
| [riscv-tests](https://github.com/riscv-software-src/riscv-tests) | BSD-3-Clause |
| [riscv-formal](https://github.com/YosysHQ/riscv-formal) | ISC |
| [CoreMark](https://github.com/eembc/coremark) | Apache-2.0, with an agreement on the use of the CoreMark trademark |
| [Embench](https://github.com/embench/embench-iot) | GPL-3.0-or-later; some programs also under other licenses |

The patch in `tb/formal/patches` quotes a few lines of riscv-formal.

The tools are not part of this repository. The setup scripts pin these:

| Tool | License |
|---|---|
| [Spike](https://github.com/riscv-software-src/riscv-isa-sim) | BSD-3-Clause |
| [Verilator](https://github.com/verilator/verilator) | LGPL-3.0-only or Artistic-2.0 |
| [Yosys](https://github.com/YosysHQ/yosys), [yosys-slang](https://github.com/povik/yosys-slang) and [SymbiYosys](https://github.com/YosysHQ/sby), from the [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) | ISC |
| [Boolector](https://github.com/Boolector/boolector), from the OSS CAD Suite | MIT |
| [Sail RISC-V model](https://github.com/riscv/sail-riscv) | BSD-2-Clause |
| [riscv-arch-test](https://github.com/riscv-non-isa/riscv-arch-test) | BSD-3-Clause or Apache-2.0 for code, CC-BY-4.0 for documentation |
| [riscv-unified-db](https://github.com/riscv/riscv-unified-db), used by riscv-arch-test | BSD-3-Clause-Clear |
| cocotb | BSD-3-Clause |
| pytest, pluggy, iniconfig, find_libpython, ruff | MIT |
| Pygments | BSD-2-Clause |
| packaging | Apache-2.0 or BSD-2-Clause |

Some of these contain or install further packages with licenses of their own. GCC, binutils, the device
tree compiler, Icarus Verilog, ShellCheck, Ruby and picolibc come from the distribution.

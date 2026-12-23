# Builds the riscv-tests programs listed in tests.txt with the project's
# compiler flags, from the pinned third_party/riscv-tests.
#
#   make -C sw/riscv-tests    build $(BUILD)/<suite>-p-<test>.elf for every test
#
# The programs use the repository's "p" environment (physical addresses, one
# hart). At most JOBS jobs run in parallel (default 2). To run the programs on
# Spike and check tests.txt itself, use scripts/riscv_tests_on_spike.py.

ROOT  := $(abspath ../..)
BUILD ?= $(ROOT)/build/riscv-tests
JOBS  ?= 2
SRC   := $(ROOT)/third_party/riscv-tests
CROSS ?= riscv64-unknown-elf-

TESTS := $(shell awk '$$1 ~ /^rv/ { print $$1 "-p-" $$2 }' tests.txt)
ELFS  := $(TESTS:%=$(BUILD)/%.elf)

CFLAGS := -march=rv32im_zicsr_zifencei -mabi=ilp32 -static -mcmodel=medany \
          -fvisibility=hidden -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments \
          -I$(SRC)/env/p -I$(SRC)/isa/macros/scalar -T$(SRC)/env/p/link.ld
DEPS   := $(wildcard $(SRC)/env/p/* $(SRC)/env/*.h $(SRC)/isa/macros/scalar/*.h)

MAKEFLAGS += -j$(JOBS)

.PHONY: all
all: $(ELFS)
	@test -n "$(ELFS)" || { echo "no tests in tests.txt" >&2; exit 1; }

# The 32-bit tests include the source of the 64-bit ones, so every source in
# isa/ is a dependency.
SOURCES := $(wildcard $(SRC)/isa/rv*/*.S)

$(BUILD)/%.elf: $(DEPS) $(SOURCES) Makefile
	@mkdir -p $(@D)
	$(CROSS)gcc $(CFLAGS) -o $@ $(SRC)/isa/$(subst -p-,/,$*).S

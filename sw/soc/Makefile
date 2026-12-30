# Builds the directed program for the system on chip, $(BUILD)/io_test.elf and .hex.
# The benchmarks for it are built in sw/benchmarks, with PLATFORM=soc.

ROOT      := $(abspath ../..)
BUILD     ?= $(ROOT)/build/soc/programs
RAM_BYTES := 131072
CROSS     ?= riscv64-unknown-elf-
PYTHON    ?= $(ROOT)/.venv/bin/python
DIRECTED  := $(ROOT)/sw/directed

CFLAGS := -march=rv32im_zicsr_zifencei -mabi=ilp32 -static -nostdlib -nostartfiles \
          -Wl,--no-warn-rwx-segments -T link_soc.ld -Wl,--defsym=RAM_BYTES=$(RAM_BYTES)

.PHONY: all
all: $(BUILD)/io_test.elf $(BUILD)/io_test.hex

$(BUILD)/%.elf: %.S soc.h link_soc.ld $(DIRECTED)/test_macros.h $(DIRECTED)/trap_macros.h Makefile
	@mkdir -p $(@D)
	$(CROSS)gcc $(CFLAGS) -I$(DIRECTED) -o $@ $<

$(BUILD)/%.hex: $(BUILD)/%.elf elf_to_hex.py
	$(PYTHON) elf_to_hex.py $(CROSS)objcopy $(RAM_BYTES) $< $@

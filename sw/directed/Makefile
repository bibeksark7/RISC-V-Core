# Builds the directed test programs into $(BUILD)/<program>.elf.
#
#   make -C sw/directed         build every program
#   PROGRAMS="fence_i ..."      build only these
#
# Every .S file here is one program; test_macros.h describes how it reports a
# failure.

ROOT     := $(abspath ../..)
BUILD    ?= $(ROOT)/build/directed
PROGRAMS ?= $(basename $(wildcard *.S))
CROSS    ?= riscv64-unknown-elf-

CFLAGS := -march=rv32im_zicsr_zifencei -mabi=ilp32 -static -nostdlib -nostartfiles \
          -Wl,--no-warn-rwx-segments -T$(ROOT)/sw/common/link.ld

.PHONY: all
all: $(PROGRAMS:%=$(BUILD)/%.elf)

$(BUILD)/%.elf: %.S test_macros.h trap_macros.h $(ROOT)/sw/common/link.ld Makefile
	@mkdir -p $(@D)
	$(CROSS)gcc $(CFLAGS) -o $@ $<

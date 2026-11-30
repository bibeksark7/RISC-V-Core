# Builds the HTIF hello-world into $(BUILD)/hello.elf.
#   make -C sw/hello            build
#   make -C sw/hello run-spike  build and run on Spike (spike must be on PATH)
#   EXIT_CODE=<n>               build a variant that exits with code n (use its own BUILD)

ROOT   := $(abspath ../..)
COMMON := $(ROOT)/sw/common
BUILD  ?= $(ROOT)/build/sw/hello

CROSS  ?= riscv64-unknown-elf-
CC     := $(CROSS)gcc
ISA    := rv32im_zicsr_zifencei
ABI    := ilp32
EXIT_CODE ?= 0

CFLAGS  := -march=$(ISA) -mabi=$(ABI) -O2 -g -std=c11 -ffreestanding -fno-builtin \
           -Wall -Wextra -Werror -I$(COMMON) -DEXIT_CODE=$(EXIT_CODE)
LDFLAGS := -nostdlib -nostartfiles -static -T $(COMMON)/link.ld -Wl,--no-warn-rwx-segments

SRCS := $(COMMON)/crt0.S $(COMMON)/htif.c hello.c

.PHONY: all run-spike clean
all: $(BUILD)/hello.elf

$(BUILD)/hello.elf: $(SRCS) $(COMMON)/htif.h $(COMMON)/link.ld | $(BUILD)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $(SRCS) -lgcc

$(BUILD):
	mkdir -p $@

run-spike: $(BUILD)/hello.elf
	spike --isa=$(ISA) $<

clean:
	rm -rf $(BUILD)

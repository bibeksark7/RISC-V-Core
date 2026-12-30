# Builds the benchmarks into $(BUILD): CoreMark, Dhrystone and Embench.
#
#   make -C sw/benchmarks                     every program
#   make -C sw/benchmarks PROGRAMS="crc32"    only the named ones
#   make -s -C sw/benchmarks flags            print the compiler flags
#   make -s -C sw/benchmarks list             print the names of the programs
#   make -C sw/benchmarks PLATFORM=soc        the same programs for the system on chip
#
# The sources come from third_party and are not changed. Each suite needs a few functions
# from us, in the folder with its name. Every program is linked with picolibc (package
# picolibc-riscv64-unknown-elf) and must fit in 128 KiB (common/link.ld).
#
# PLATFORM=soc changes only the startup code, the console and the linker script, and builds into
# another folder. It also makes a .hex file with the contents of the RAM (sw/soc/elf_to_hex.py).
# RAM_BYTES is the size of that RAM.
#
# scripts/benchmarks.py runs the programs. At most JOBS jobs run in parallel (default 2).

ROOT   := $(abspath ../..)
PLATFORM  ?= core
RAM_BYTES ?= 131072
BUILD  ?= $(ROOT)/build/$(if $(filter soc,$(PLATFORM)),soc/benchmarks,benchmarks)
JOBS   ?= 2
CROSS  ?= riscv64-unknown-elf-
CC     := $(CROSS)gcc
PYTHON ?= $(ROOT)/.venv/bin/python
COMMON := $(ROOT)/sw/common
SOC    := $(ROOT)/sw/soc
THIRD  := $(ROOT)/third_party

MAKEFLAGS += -j$(JOBS)

comma := ,

# OPT is the fixed set that every core is compared with. OPT_MAX is for one more CoreMark.
ARCH    := -march=rv32im_zicsr_zifencei -mabi=ilp32
OPT     := -O2
OPT_MAX := -O3 -funroll-loops

# The release build of the C library is compiled for speed, the default one for size.
LIBC := --specs=picolibc.specs --picolibc-buildtype=release
LINK_SCRIPT := $(if $(filter soc,$(PLATFORM)),$(SOC)/link_soc.ld,common/link.ld)
LINK := -nostartfiles -static -T $(LINK_SCRIPT) -Wl,--no-warn-rwx-segments \
    $(if $(filter soc,$(PLATFORM)),-Wl$(comma)--defsym=RAM_BYTES=$(RAM_BYTES))
# For our own files. The suites are compiled without warnings.
WARN := -Wall -Wextra -Werror -Icommon -I$(COMMON) -I$(SOC)

EMBENCH_PROGRAMS := $(sort $(notdir $(wildcard $(THIRD)/embench-iot/src/*)))
COREMARK_PROGRAMS := coremark-short coremark-performance coremark-validation \
    coremark-max-short coremark-max-performance coremark-max-validation
PROGRAMS ?= $(COREMARK_PROGRAMS) dhrystone $(EMBENCH_PROGRAMS)

.PHONY: all flags list clean
all: $(PROGRAMS:%=$(BUILD)/%.elf) $(if $(filter soc,$(PLATFORM)),$(PROGRAMS:%=$(BUILD)/%.hex))

flags:
	@echo 'OPT=$(OPT)'
	@echo 'OPT_MAX=$(OPT_MAX)'
	@echo 'ARCH=$(ARCH)'

list:
	@echo $(PROGRAMS)

clean:
	rm -rf $(BUILD)

$(BUILD)/%.hex: $(BUILD)/%.elf $(SOC)/elf_to_hex.py
	$(PYTHON) $(SOC)/elf_to_hex.py $(CROSS)objcopy $(RAM_BYTES) $< $@

# Startup, counters and console are the same for every program and are not measured.
SUPPORT := $(addprefix $(BUILD)/support/,start.o bench.o \
    $(if $(filter soc,$(PLATFORM)),console_soc.o,console_htif.o htif.o))
SUPPORT_HDRS := common/bench.h common/console.h $(COMMON)/htif.h $(SOC)/soc.h

vpath %.c common $(COMMON) $(SOC)

$(BUILD)/support/%.o: %.c $(SUPPORT_HDRS) Makefile
	mkdir -p $(@D)
	$(CC) $(OPT) $(ARCH) $(LIBC) $(WARN) -c -o $@ $<

$(BUILD)/support/%.o: common/%.S $(SOC)/soc.h Makefile
	mkdir -p $(@D)
	$(CC) $(ARCH) $(if $(filter soc,$(PLATFORM)),-DSOC) -I$(SOC) -c -o $@ $<

# ------------------------------------------------------------------- CoreMark
#
# A result counts only if the timed part takes at least 10 seconds, and the run with the
# validation seeds must pass too. The clock is that of the FPGA
# build. The short programs are for the comparison with Spike.

CLOCK_HZ       := 40000000
ITERATIONS     := 1200
ITERATIONS_MAX := 1350
SHORT          := 10
COREMARK       := $(THIRD)/coremark
COREMARK_SRCS := $(addprefix $(COREMARK)/,core_list_join.c core_main.c core_matrix.c core_state.c core_util.c)

# Flags and defines from the name of the program.
cm_opt   = $(if $(findstring -max-,$(1)),$(OPT_MAX),$(OPT))
cm_seeds = $(if $(findstring validation,$(1)),VALIDATION_RUN,PERFORMANCE_RUN)
cm_count = $(if $(findstring short,$(1)),$(SHORT),$(if $(findstring -max-,$(1)),$(ITERATIONS_MAX),$(ITERATIONS)))
cm_flags = $(call cm_opt,$(1)) $(ARCH) $(LIBC) -Icoremark -I$(COREMARK) -D$(call cm_seeds,$(1)) \
    -DITERATIONS=$(call cm_count,$(1)) -DCLOCK_HZ=$(CLOCK_HZ) -DFLAGS_STR='"$(call cm_opt,$(1)) $(ARCH)"'

$(COREMARK_PROGRAMS:%=$(BUILD)/%.elf): $(BUILD)/%.elf: $(SUPPORT) $(COREMARK_SRCS) $(COREMARK)/coremark.h \
    $(wildcard coremark/*) $(LINK_SCRIPT)
	$(CC) $(call cm_flags,$*) $(WARN) -c -o $(BUILD)/$*.port.o coremark/core_portme.c
	$(CC) $(call cm_flags,$*) -w $(LINK) -o $@ $(COREMARK_SRCS) $(BUILD)/$*.port.o $(SUPPORT)

# ------------------------------------------------------------------ Dhrystone
#
# The sources use old C, so they need the options that riscv-tests gives for it.

DHRYSTONE := $(THIRD)/riscv-tests/benchmarks/dhrystone
DHRYSTONE_FLAGS := $(OPT) $(ARCH) $(LIBC) -std=gnu99 -Wno-implicit-int -Wno-implicit-function-declaration -w \
    -I$(DHRYSTONE)/../common -I$(DHRYSTONE)/../../env

$(BUILD)/dhrystone.elf: $(SUPPORT) $(wildcard $(DHRYSTONE)/*) dhrystone/port.c $(LINK_SCRIPT)
	$(CC) $(OPT) $(ARCH) $(LIBC) $(WARN) -c -o $(BUILD)/dhrystone.port.o dhrystone/port.c
	$(CC) $(DHRYSTONE_FLAGS) -Ddebug_printf=dhrystone_log -c -o $(BUILD)/dhrystone.main.o $(DHRYSTONE)/dhrystone_main.c
	$(CC) $(DHRYSTONE_FLAGS) $(LINK) -o $@ $(DHRYSTONE)/dhrystone.c $(BUILD)/dhrystone.main.o \
	    $(BUILD)/dhrystone.port.o $(SUPPORT)

# -------------------------------------------------------------------- Embench
#
# CPU_MHZ scales the number of repetitions. With 1 the reference machine needs about four
# million cycles for each program.

EMBENCH := $(THIRD)/embench-iot
EMBENCH_FLAGS := $(OPT) $(ARCH) $(LIBC) -I$(EMBENCH)/support -DCPU_MHZ=1 -DWARMUP_HEAT=1

$(BUILD)/embench-board.o: embench/board.c common/bench.h Makefile
	mkdir -p $(@D)
	$(CC) $(EMBENCH_FLAGS) $(WARN) -c -o $@ $<

# The second $$ of the wildcard waits until the name of the program is known.
.SECONDEXPANSION:
$(EMBENCH_PROGRAMS:%=$(BUILD)/%.elf): $(BUILD)/%.elf: $(SUPPORT) $(BUILD)/embench-board.o \
    $(wildcard $(EMBENCH)/support/*) $$(wildcard $(EMBENCH)/src/$$*/*) $(LINK_SCRIPT)
	$(CC) $(EMBENCH_FLAGS) -w $(LINK) -o $@ $(wildcard $(EMBENCH)/src/$*/*.c) \
	    $(EMBENCH)/support/main.c $(EMBENCH)/support/beebsc.c $(BUILD)/embench-board.o $(SUPPORT) -lm

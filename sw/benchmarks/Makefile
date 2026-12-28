# Builds the benchmarks into $(BUILD): CoreMark, Dhrystone and Embench.
#
#   make -C sw/benchmarks                     every program
#   make -C sw/benchmarks PROGRAMS="crc32"    only the named ones
#   make -s -C sw/benchmarks flags            print the compiler flags
#   make -s -C sw/benchmarks list             print the names of the programs
#
# The sources come from third_party and are not changed. Each suite needs a few functions
# from us, in the folder with its name. Every program is linked with picolibc (package
# picolibc-riscv64-unknown-elf) and must fit in 128 KiB (common/link.ld).
#
# scripts/benchmarks.py runs the programs. At most JOBS jobs run in parallel (default 2).

ROOT   := $(abspath ../..)
BUILD  ?= $(ROOT)/build/benchmarks
JOBS   ?= 2
CROSS  ?= riscv64-unknown-elf-
CC     := $(CROSS)gcc
COMMON := $(ROOT)/sw/common
THIRD  := $(ROOT)/third_party

MAKEFLAGS += -j$(JOBS)

# OPT is the fixed set that every core is compared with. OPT_MAX is for one more CoreMark.
ARCH    := -march=rv32im_zicsr_zifencei -mabi=ilp32
OPT     := -O2
OPT_MAX := -O3 -funroll-loops

# The release build of the C library is compiled for speed, the default one for size.
LIBC := --specs=picolibc.specs --picolibc-buildtype=release
LINK := -nostartfiles -static -T common/link.ld -Wl,--no-warn-rwx-segments
# For our own files. The suites are compiled without warnings.
WARN := -Wall -Wextra -Werror -Icommon -I$(COMMON)

EMBENCH_PROGRAMS := $(sort $(notdir $(wildcard $(THIRD)/embench-iot/src/*)))
COREMARK_PROGRAMS := coremark-short coremark-performance coremark-validation \
    coremark-max-short coremark-max-performance coremark-max-validation
PROGRAMS ?= $(COREMARK_PROGRAMS) dhrystone $(EMBENCH_PROGRAMS)

.PHONY: all flags list clean
all: $(PROGRAMS:%=$(BUILD)/%.elf)

flags:
	@echo 'OPT=$(OPT)'
	@echo 'OPT_MAX=$(OPT_MAX)'
	@echo 'ARCH=$(ARCH)'

list:
	@echo $(PROGRAMS)

clean:
	rm -rf $(BUILD)

# Startup, counters and console are the same for every program and are not measured.
SUPPORT := $(addprefix $(BUILD)/support/,start.o bench.o htif.o)

$(BUILD)/support/%.o: common/%.c common/bench.h $(COMMON)/htif.h Makefile
	mkdir -p $(@D)
	$(CC) $(OPT) $(ARCH) $(LIBC) $(WARN) -c -o $@ $<

$(BUILD)/support/%.o: common/%.S Makefile
	mkdir -p $(@D)
	$(CC) $(ARCH) -c -o $@ $<

$(BUILD)/support/htif.o: $(COMMON)/htif.c $(COMMON)/htif.h Makefile
	mkdir -p $(@D)
	$(CC) $(OPT) $(ARCH) $(LIBC) $(WARN) -c -o $@ $<

# ------------------------------------------------------------------- CoreMark
#
# A result counts only if the timed part takes at least 10 seconds, and the run with the
# validation seeds must pass too. The clock is assumed: it is the one planned for the FPGA
# build. The short programs are for the comparison with Spike.

CLOCK_HZ       := 50000000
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
    $(wildcard coremark/*) common/link.ld
	$(CC) $(call cm_flags,$*) $(WARN) -c -o $(BUILD)/$*.port.o coremark/core_portme.c
	$(CC) $(call cm_flags,$*) -w $(LINK) -o $@ $(COREMARK_SRCS) $(BUILD)/$*.port.o $(SUPPORT)

# ------------------------------------------------------------------ Dhrystone
#
# The sources use old C, so they need the options that riscv-tests gives for it.

DHRYSTONE := $(THIRD)/riscv-tests/benchmarks/dhrystone
DHRYSTONE_FLAGS := $(OPT) $(ARCH) $(LIBC) -std=gnu99 -Wno-implicit-int -Wno-implicit-function-declaration -w \
    -I$(DHRYSTONE)/../common -I$(DHRYSTONE)/../../env

$(BUILD)/dhrystone.elf: $(SUPPORT) $(wildcard $(DHRYSTONE)/*) dhrystone/port.c common/link.ld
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
    $(wildcard $(EMBENCH)/support/*) $$(wildcard $(EMBENCH)/src/$$*/*) common/link.ld
	$(CC) $(EMBENCH_FLAGS) -w $(LINK) -o $@ $(wildcard $(EMBENCH)/src/$*/*.c) \
	    $(EMBENCH)/support/main.c $(EMBENCH)/support/beebsc.c $(BUILD)/embench-board.o $(SUPPORT) -lm

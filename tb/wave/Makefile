# Waveform of a directed program on the in-order core, for looking at the pipeline.
#
#   make -C tb/wave                     write $(BUILD)/hazards.fst and print where to look
#   make -C tb/wave PROGRAM=branches    the same for another program of sw/directed
#   make -C tb/wave test                check that the target fails when it should
#
# No workflow and no checkpoint runs this. docs/waveform_notes.md says what to show in a
# viewer. Verilator needs the headers of the package liblz4-dev for FST files.

ROOT      := $(abspath ../..)
BUILD     ?= $(ROOT)/build/wave
RTL       := $(ROOT)/rtl
HARNESS   := $(ROOT)/tb/harness
VERILATOR ?= verilator
PYTHON    ?= $(ROOT)/.venv/bin/python
PROGRAM   ?= hazards

SRCS := $(addprefix $(RTL)/,common/core_pkg.sv common/alu.sv common/branch_compare.sv \
    common/decoder.sv common/load_align.sv common/muldiv.sv common/pma_check.sv common/store_align.sv \
    priv/csr_file.sv inorder/fetch_unit.sv inorder/regfile.sv inorder/rvfi_port.sv \
    inorder/inorder_core.sv) $(HARNESS)/tb_top.sv $(CURDIR)/wave_events.sv
CPPS := $(CURDIR)/main.cpp $(addprefix $(HARNESS)/,elf_loader.cpp htif.cpp mem_port.cpp memory.cpp)

.PHONY: all test clean
all: $(BUILD)/sim/Vtb
	$(MAKE) --no-print-directory -s -C $(ROOT)/sw/directed PROGRAMS=$(PROGRAM)
	$(BUILD)/sim/Vtb $(ROOT)/build/directed/$(PROGRAM).elf $(BUILD)/$(PROGRAM).fst

# --trace-structs gives every field of the pipeline registers its own name in the file.
$(BUILD)/sim/Vtb: $(SRCS) $(CPPS) $(wildcard $(HARNESS)/*.h) Makefile
	@echo '#include <lz4.h>' | $(CXX) -E -x c++ - >/dev/null 2>&1 || \
	    { echo "tb/wave: lz4.h is missing; install the package liblz4-dev" >&2; exit 1; }
	mkdir -p $(BUILD)/sim
	MAKEFLAGS= MFLAGS= $(VERILATOR) --cc --exe --build -j 1 -Wall --trace-fst --trace-structs \
	    --timescale-override 1ns/1ns --top-module tb_top \
	    +define+CORE_MODULE=inorder_core +define+CORE_HAS_PMA +define+CORE_HAS_RVFI_EN --Mdir $(BUILD)/sim -o Vtb \
	    -CFLAGS "-Wall -Wextra -Werror -I$(HARNESS)" $(SRCS) $(CPPS) > $(BUILD)/build.log 2>&1 || \
	    { tail -n 20 $(BUILD)/build.log >&2; exit 1; }

test: all
	$(PYTHON) -m pytest -q -p no:cacheprovider tests

clean:
	rm -rf $(BUILD)

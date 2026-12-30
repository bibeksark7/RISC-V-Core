# Simulation of the system on chip (docs/spec.md, section 2.1).
#
#   make -C tb/soc         build $(BUILD)/soc/Vsoc, for lockstep with Spike, and
#                          $(BUILD)/soc-norvfi/Vsoc, with the parameters of the FPGA build
#   make -C tb/soc lint    lint both
#
# The Spike model, the checker and the ELF loader are those of tb/harness. RTL is the folder with the
# sources; the tests build changed copies of it. COPT replaces the compiler's optimization.
# scripts/soc_programs.py runs the programs.

ROOT      := $(abspath ../..)
HARNESS   := $(ROOT)/tb/harness
BUILD     ?= $(ROOT)/build/soc
RTL       ?= $(ROOT)/rtl
OBJ       := $(ROOT)/build/harness/obj
VERILATOR ?= verilator
TOOLS_DIR ?= $(HOME)/tools
SPIKE_DIR ?= $(TOOLS_DIR)/spike
COPT      ?=

SRCS := $(addprefix $(RTL)/,common/core_pkg.sv common/alu.sv common/branch_compare.sv \
    common/decoder.sv common/load_align.sv common/muldiv.sv common/pma_check.sv common/store_align.sv \
    priv/csr_file.sv inorder/fetch_unit.sv inorder/regfile.sv inorder/rvfi_port.sv \
    inorder/inorder_core.sv soc/soc_ram.sv soc/uart.sv soc/board_output.sv soc/soc_top.sv) soc_tb.sv \
    $(addprefix ../sva/,fetch_sva.sv bind_fetch_unit.sv dmem_sva.sv inorder_sva.sv bind_inorder_core.sv \
    rvfi_sva.sv rvfi_off_sva.sv soc_sva.sv bind_soc.sv)
OBJS := $(addprefix $(OBJ)/,cosim.o elf_loader.o memory.o rvfi.o spike_model.o)
HDRS := uart_receiver.h $(wildcard $(HARNESS)/*.h)

# Reuses compiled objects of Verilator's runtime, as tb/harness does.
export OBJCACHE := $(ROOT)/tb/unit/cached_compile.sh
export UNIT_OBJECT_CACHE ?= $(ROOT)/build/harness/object_cache

CXXFLAGS_ := -Wall -Wextra -Werror -I$(HARNESS) -isystem $(SPIKE_DIR)/include
SPIKE_LIBS := -Wl,--no-as-needed -L$(SPIKE_DIR)/lib -Wl,-rpath,$(SPIKE_DIR)/lib -lriscv -lfesvr -ldisasm \
    -lsoftfloat -ldl -lpthread

.PHONY: all lint clean shared
all: $(BUILD)/soc/Vsoc $(BUILD)/soc-norvfi/Vsoc

# One rule builds both, since only a parameter differs.
$(BUILD)/soc/Vsoc: RVFI := 1
$(BUILD)/soc-norvfi/Vsoc: RVFI := 0
$(BUILD)/soc/Vsoc $(BUILD)/soc-norvfi/Vsoc: $(SRCS) main.cpp $(HDRS) $(OBJS) Makefile
	mkdir -p $(@D)
	MAKEFLAGS=s MFLAGS= $(VERILATOR) --cc --exe --assert --build -j 1 -Wall --top-module soc_tb \
	    -GRVFI_EN=$(RVFI) --Mdir $(@D) -o Vsoc -CFLAGS "$(CXXFLAGS_) -DSOC_RVFI=$(RVFI)" \
	    -LDFLAGS "$(SPIKE_LIBS)" $(if $(COPT),-MAKEFLAGS "OPT_FAST=$(COPT) OPT_SLOW=$(COPT)") \
	    $(SRCS) $(CURDIR)/main.cpp $(OBJS)

# The harness knows when its objects are out of date. The empty recipe makes this make look at their
# times again, so that nothing is built when they did not change.
$(OBJS): shared ; @:
shared:
	$(MAKE) --no-print-directory -s -C $(HARNESS) JOBS=1 $(OBJS)

lint:
	$(VERILATOR) --lint-only -Wall --top-module soc_tb -GRVFI_EN=1 $(SRCS)
	$(VERILATOR) --lint-only -Wall --top-module soc_tb -GRVFI_EN=0 $(SRCS)

clean:
	rm -rf $(BUILD)/soc $(BUILD)/soc-norvfi

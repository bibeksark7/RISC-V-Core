# Test harness build.
#
#   make -C tb/harness              build every harness variant and the memory model
#                                   unit test
#   make -C tb/harness coverage     build the variants that count functional coverage
#   make -C tb/harness code_coverage  build the variants that count lines and toggles
#   make -C tb/harness lint         lint the simulation top with the core of each variant
#   make -C tb/harness test         build, then run the harness tests (pytest)
#   make -C tb/harness spike_exec   build the program that runs single
#                                   instructions on Spike (used by tb/unit)
#
# Each harness variant is $(BUILD)/<variant>/Vtb. The C++ files that do not
# depend on the variant are compiled once, into $(OBJ). RAM_BYTES is the
# RAM size of the build (spec 11.5). VARIANTS and COV_VARIANTS list the variants. RTL is the
# folder with the core's sources; the mutant tests (tests/test_core.py) build one
# variant from a changed copy of it into another BUILD folder. COV is the folder with the
# coverage model, for the same purpose.
# COPT replaces the compiler's optimization of the simulated core; the mutants, which
# run short programs, are built with -O0.
# At most JOBS jobs run in parallel (default 2), one per variant or C++ file. PYTHON is
# the interpreter with the project's requirements (default: the .venv folder).
# SPIKE_DIR is the Spike installation the harness links for co-simulation
# (default: $(TOOLS_DIR)/spike, as set up by scripts/tool_env.sh).

ROOT      := $(abspath ../..)
BUILD     ?= $(ROOT)/build/harness
OBJ       ?= $(ROOT)/build/harness/obj
RTL       ?= $(ROOT)/rtl
COV       ?= ../cov
VERILATOR ?= verilator
CXX       ?= g++
JOBS      ?= 2
# "make clean all" must finish cleaning before it builds.
ifeq ($(filter clean,$(MAKECMDGOALS)),)
MAKEFLAGS += -j$(JOBS)
endif
PYTHON    ?= $(ROOT)/.venv/bin/python
TOOLS_DIR ?= $(HOME)/tools
SPIKE_DIR ?= $(TOOLS_DIR)/spike

# Sources of each core, with the assertions bound to its blocks. Packages first.
SRCS_stub_core    := stub/stub_core.sv
SRCS_inorder_core := $(addprefix $(RTL)/,common/core_pkg.sv common/alu.sv common/branch_compare.sv \
    common/decoder.sv common/load_align.sv common/muldiv.sv common/pma_check.sv common/store_align.sv \
    priv/csr_file.sv inorder/fetch_unit.sv inorder/regfile.sv inorder/rvfi_port.sv \
    inorder/inorder_core.sv) $(addprefix ../sva/,fetch_sva.sv bind_fetch_unit.sv dmem_sva.sv \
    inorder_sva.sv bind_inorder_core.sv)

# Coverage: the bins on the RVFI port, for every core, and those inside each core.
COV_SRCS         := $(addprefix $(COV)/,cov_pkg.sv rvfi_cov.sv bind_rvfi_cov.sv)
COV_inorder_core := $(addprefix $(COV)/,inorder_cov.sv bind_inorder_cov.sv)

# Reuses compiled objects of Verilator's runtime, which are most of a build.
export OBJCACHE := $(ROOT)/tb/unit/cached_compile.sh
export UNIT_OBJECT_CACHE ?= $(ROOT)/build/harness/object_cache

# Assertions bound to the simulation top level.
SVA_SRCS := $(addprefix ../sva/,irq_sva.sv rvfi_sva.sv rvfi_off_sva.sv bind_tb_top.sv)

RAM_BYTES ?= 16777216
COPT      ?=

SHARED_OBJS  := $(addprefix $(OBJ)/,cosim.o elf_loader.o htif.o mem_port.o memory.o rvfi.o spike_model.o)
HARNESS_HDRS := $(wildcard *.h)
CXXWARN      := -Wall -Wextra -Werror
# Spike's headers are included as system headers: the warning flags apply to
# the harness code only.
SPIKE_CFLAGS := -isystem $(SPIKE_DIR)/include
# Verilator puts the libraries in front of the shared objects. Without --no-as-needed the linker
# would drop those that main.o does not use itself, which depends on its optimization.
SPIKE_LIBS   := -Wl,--no-as-needed -L$(SPIKE_DIR)/lib -Wl,-rpath,$(SPIKE_DIR)/lib -lriscv -lfesvr -ldisasm -lsoftfloat -ldl -lpthread

# variant name, core, NRET, FETCH_WIDTH, whether the core has a PMA table, which
# fixes its RAM size (pma) or not (nopma), and whether it is built with its RVFI
# port (rvfi) or with RVFI_EN = 0 (norvfi). stub-fixed-ram is the stub core
# built as if it had a PMA table, to test the harness's RAM size check. A last field "cov"
# adds functional coverage and "code" adds line and toggle coverage. Both make a run slower.
VARIANTS ?= stub-nret1:stub_core:1:1:nopma:rvfi stub-nret2:stub_core:2:2:nopma:rvfi \
    stub-fixed-ram:stub_core:1:1:pma:rvfi \
    inorder:inorder_core:1:1:pma:rvfi inorder-norvfi:inorder_core:1:1:pma:norvfi
COV_VARIANTS ?= inorder-cov:inorder_core:1:1:pma:rvfi:cov
CODE_VARIANTS ?= inorder-code:inorder_core:1:1:pma:rvfi:code

name   = $(word 1,$(subst :, ,$(1)))
core   = $(word 2,$(subst :, ,$(1)))
nret   = $(word 3,$(subst :, ,$(1)))
fw     = $(word 4,$(subst :, ,$(1)))
pma    = $(filter pma,$(word 5,$(subst :, ,$(1))))
norvfi = $(filter norvfi,$(word 6,$(subst :, ,$(1))))
cov    = $(filter cov,$(word 7,$(subst :, ,$(1))))
code   = $(filter code,$(word 7,$(subst :, ,$(1))))
srcs   = $(SRCS_$(call core,$(1))) $(if $(call cov,$(1)),$(COV_SRCS) $(COV_$(call core,$(1))))

# Verilator options that select the core and its parameters for a variant.
vopts = --top-module tb_top -GNRET=$(call nret,$(1)) -GFETCH_WIDTH=$(call fw,$(1)) \
    -GRAM_BYTES=$(RAM_BYTES) +define+CORE_MODULE=$(call core,$(1)) \
    $(if $(call pma,$(1)),+define+CORE_HAS_PMA) \
    $(if $(call norvfi,$(1)),+define+CORE_HAS_RVFI_EN -GRVFI_EN=0) \
    $(if $(call cov,$(1)),--coverage-user) $(if $(call code,$(1)),--coverage-line --coverage-toggle)

.PHONY: all coverage code_coverage lint test clean spike_exec
all: $(foreach v,$(VARIANTS),$(BUILD)/$(call name,$(v))/Vtb) $(BUILD)/test_mem_port

coverage: $(foreach v,$(COV_VARIANTS),$(BUILD)/$(call name,$(v))/Vtb)

code_coverage: $(foreach v,$(CODE_VARIANTS),$(BUILD)/$(call name,$(v))/Vtb)

$(OBJ)/%.o: %.cpp $(HARNESS_HDRS) Makefile
	mkdir -p $(@D)
	$(CXX) -std=c++17 -O2 $(CXXWARN) $(SPIKE_CFLAGS) -c -o $@ $<

define variant_rule
$(BUILD)/$(call name,$(1))/Vtb: main.cpp $(HARNESS_HDRS) $(SHARED_OBJS) tb_top.sv $(call srcs,$(1)) $(SVA_SRCS) Makefile
	mkdir -p $(BUILD)/$(call name,$(1))
	MAKEFLAGS=s MFLAGS= $(VERILATOR) --cc --exe --assert --build -j 1 -Wall $(call vopts,$(1)) \
	    --Mdir $(BUILD)/$(call name,$(1)) -o Vtb \
	    -CFLAGS "$(CXXWARN) -I$(CURDIR) $(SPIKE_CFLAGS) -DHARNESS_NRET=$(call nret,$(1)) -DHARNESS_FETCH_WIDTH=$(call fw,$(1)) -DHARNESS_RAM_BYTES=$(RAM_BYTES)u -DHARNESS_RVFI=$(if $(call norvfi,$(1)),0,1) $(if $(call pma,$(1)),-DHARNESS_FIXED_RAM)" \
	    -LDFLAGS "$(SPIKE_LIBS)" $(if $(COPT),-MAKEFLAGS "OPT_FAST=$(COPT) OPT_SLOW=$(COPT)") \
	    tb_top.sv $(call srcs,$(1)) $(SVA_SRCS) $(CURDIR)/main.cpp $(SHARED_OBJS)
endef
$(foreach v,$(VARIANTS) $(COV_VARIANTS) $(CODE_VARIANTS),$(eval $(call variant_rule,$(v))))

$(BUILD)/test_mem_port: test_mem_port.cpp mem_port.cpp memory.cpp mem_port.h memory.h Makefile
	mkdir -p $(BUILD)
	$(CXX) -std=c++17 -O2 -g $(CXXWARN) -o $@ test_mem_port.cpp mem_port.cpp memory.cpp

spike_exec: $(BUILD)/spike_exec
$(BUILD)/spike_exec: $(OBJ)/spike_exec.o $(OBJ)/spike_model.o $(OBJ)/memory.o
	$(CXX) -o $@ $^ $(SPIKE_LIBS)

lint:
	$(foreach v,$(VARIANTS) $(COV_VARIANTS) $(CODE_VARIANTS),$(VERILATOR) --lint-only -Wall $(call vopts,$(v)) \
	    tb_top.sv $(call srcs,$(v)) $(SVA_SRCS) &&) true

test: all
	$(ROOT)/scripts/harness_tests.sh $(PYTHON)

clean:
	rm -rf $(BUILD)

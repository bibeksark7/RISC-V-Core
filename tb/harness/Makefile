# Test harness build.
#
#   make -C tb/harness              build the harness for the stub core (NRET 1 and 2)
#                                   and the memory model unit test
#   make -C tb/harness lint         lint the simulation top and the core with Verilator
#   make -C tb/harness test         build, then run the harness tests (pytest)
#   make -C tb/harness spike_exec   build the program that runs single
#                                   instructions on Spike (used by tb/unit)
#
# Each harness variant is $(BUILD)/<variant>/Vtb. The C++ files that do not
# depend on the variant are compiled once, into $(BUILD)/obj. RAM_BYTES is the
# RAM size of the build (spec 11.5). The core is chosen with
# CORE (module name) and CORE_SRCS (its sources); the default is the stub core.
# At most JOBS jobs run in parallel (default 2), one per variant or C++ file. PYTHON is
# the interpreter with the project's requirements (default: the .venv folder).
# SPIKE_DIR is the Spike installation the harness links for co-simulation
# (default: $(TOOLS_DIR)/spike, as set up by scripts/tool_env.sh).

ROOT      := $(abspath ../..)
BUILD     ?= $(ROOT)/build/harness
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

CORE      ?= stub_core
CORE_SRCS ?= stub/stub_core.sv

# Assertions bound to the simulation top level.
SVA_SRCS := $(addprefix ../sva/,irq_sva.sv rvfi_sva.sv bind_tb_top.sv)

RAM_BYTES ?= 16777216

SHARED_OBJS  := $(addprefix $(BUILD)/obj/,cosim.o elf_loader.o htif.o mem_port.o memory.o rvfi.o spike_model.o)
HARNESS_HDRS := $(wildcard *.h)
CXXWARN      := -Wall -Wextra -Werror
# Spike's headers are included as system headers: the warning flags apply to
# the harness code only.
SPIKE_CFLAGS := -isystem $(SPIKE_DIR)/include
SPIKE_LIBS   := -L$(SPIKE_DIR)/lib -Wl,-rpath,$(SPIKE_DIR)/lib -lriscv -lfesvr -ldisasm -lsoftfloat -ldl -lpthread

# variant name, NRET, FETCH_WIDTH, and whether the core has a PMA table, which
# fixes its RAM size (pma) or not (nopma). stub-fixed-ram is the stub core
# built as if it had one, to test the harness's RAM size check.
VARIANTS := stub-nret1:1:1:nopma stub-nret2:2:2:nopma stub-fixed-ram:1:1:pma

name = $(word 1,$(subst :, ,$(1)))
nret = $(word 2,$(subst :, ,$(1)))
fw   = $(word 3,$(subst :, ,$(1)))
pma  = $(filter pma,$(word 4,$(subst :, ,$(1))))

# Verilator options that select the core and its parameters for a variant.
vopts = --top-module tb_top -GNRET=$(call nret,$(1)) -GFETCH_WIDTH=$(call fw,$(1)) \
    -GRAM_BYTES=$(RAM_BYTES) +define+CORE_MODULE=$(CORE) $(if $(call pma,$(1)),+define+CORE_HAS_PMA)

.PHONY: all lint test clean spike_exec
all: $(foreach v,$(VARIANTS),$(BUILD)/$(call name,$(v))/Vtb) $(BUILD)/test_mem_port

$(BUILD)/obj/%.o: %.cpp $(HARNESS_HDRS) Makefile
	mkdir -p $(@D)
	$(CXX) -std=c++17 -O2 $(CXXWARN) $(SPIKE_CFLAGS) -c -o $@ $<

define variant_rule
$(BUILD)/$(call name,$(1))/Vtb: main.cpp $(HARNESS_HDRS) $(SHARED_OBJS) tb_top.sv $(CORE_SRCS) $(SVA_SRCS) Makefile
	mkdir -p $(BUILD)/$(call name,$(1))
	MAKEFLAGS=s MFLAGS= $(VERILATOR) --cc --exe --assert --build -j 1 -Wall $(call vopts,$(1)) \
	    --Mdir $(BUILD)/$(call name,$(1)) -o Vtb \
	    -CFLAGS "$(CXXWARN) -I$(CURDIR) $(SPIKE_CFLAGS) -DHARNESS_NRET=$(call nret,$(1)) -DHARNESS_FETCH_WIDTH=$(call fw,$(1)) -DHARNESS_RAM_BYTES=$(RAM_BYTES)u $(if $(call pma,$(1)),-DHARNESS_FIXED_RAM)" \
	    -LDFLAGS "$(SPIKE_LIBS)" \
	    tb_top.sv $(CORE_SRCS) $(SVA_SRCS) $(CURDIR)/main.cpp $(SHARED_OBJS)
endef
$(foreach v,$(VARIANTS),$(eval $(call variant_rule,$(v))))

$(BUILD)/test_mem_port: test_mem_port.cpp mem_port.cpp memory.cpp mem_port.h memory.h Makefile
	mkdir -p $(BUILD)
	$(CXX) -std=c++17 -O2 -g $(CXXWARN) -o $@ test_mem_port.cpp mem_port.cpp memory.cpp

spike_exec: $(BUILD)/spike_exec
$(BUILD)/spike_exec: $(BUILD)/obj/spike_exec.o $(BUILD)/obj/spike_model.o $(BUILD)/obj/memory.o
	$(CXX) -o $@ $^ $(SPIKE_LIBS)

lint:
	$(foreach v,$(VARIANTS),$(VERILATOR) --lint-only -Wall $(call vopts,$(v)) \
	    tb_top.sv $(CORE_SRCS) $(SVA_SRCS) &&) true

test: all
	cd $(ROOT) && $(PYTHON) -m pytest -q tb/harness/tests

clean:
	rm -rf $(BUILD)

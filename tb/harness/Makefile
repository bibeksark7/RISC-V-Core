# Test harness build.
#
#   make -C tb/harness              build the harness for the stub core (NRET 1 and 2)
#                                   and the memory model unit test
#   make -C tb/harness lint         lint the simulation top and the core with Verilator
#   make -C tb/harness test         build, then run the harness tests (pytest)
#
# Each harness variant is $(BUILD)/<variant>/Vtb. The core is chosen with
# CORE (module name) and CORE_SRCS (its sources); the default is the stub core.
# Verilator and its C++ build use at most JOBS parallel jobs (default 2). PYTHON is
# the interpreter with the project's requirements (default: the .venv folder).

ROOT      := $(abspath ../..)
BUILD     ?= $(ROOT)/build/harness
VERILATOR ?= verilator
CXX       ?= g++
JOBS      ?= 2
PYTHON    ?= $(ROOT)/.venv/bin/python

CORE      ?= stub_core
CORE_SRCS ?= stub/stub_core.sv

HARNESS_SRCS := main.cpp elf_loader.cpp htif.cpp mem_port.cpp memory.cpp rvfi.cpp
HARNESS_HDRS := $(wildcard *.h)
CXXWARN      := -Wall -Wextra -Werror

# variant name, NRET, FETCH_WIDTH
VARIANTS := stub-nret1:1:1 stub-nret2:2:2

name = $(word 1,$(subst :, ,$(1)))
nret = $(word 2,$(subst :, ,$(1)))
fw   = $(word 3,$(subst :, ,$(1)))

.PHONY: all lint test clean
all: $(foreach v,$(VARIANTS),$(BUILD)/$(call name,$(v))/Vtb) $(BUILD)/test_mem_port

define variant_rule
$(BUILD)/$(call name,$(1))/Vtb: $(HARNESS_SRCS) $(HARNESS_HDRS) tb_top.sv $(CORE_SRCS) Makefile
	mkdir -p $(BUILD)/$(call name,$(1))
	$(VERILATOR) --cc --exe --build -j $(JOBS) -Wall --top-module tb_top \
	    -GNRET=$(call nret,$(1)) -GFETCH_WIDTH=$(call fw,$(1)) +define+CORE_MODULE=$(CORE) \
	    --Mdir $(BUILD)/$(call name,$(1)) -o Vtb \
	    -CFLAGS "$(CXXWARN) -I$(CURDIR) -DHARNESS_NRET=$(call nret,$(1)) -DHARNESS_FETCH_WIDTH=$(call fw,$(1))" \
	    tb_top.sv $(CORE_SRCS) $(addprefix $(CURDIR)/,$(HARNESS_SRCS))
endef
$(foreach v,$(VARIANTS),$(eval $(call variant_rule,$(v))))

$(BUILD)/test_mem_port: test_mem_port.cpp mem_port.cpp memory.cpp mem_port.h memory.h Makefile
	mkdir -p $(BUILD)
	$(CXX) -std=c++17 -O2 -g $(CXXWARN) -o $@ test_mem_port.cpp mem_port.cpp memory.cpp

lint:
	$(foreach v,$(VARIANTS),$(VERILATOR) --lint-only -Wall --top-module tb_top \
	    -GNRET=$(call nret,$(v)) -GFETCH_WIDTH=$(call fw,$(v)) +define+CORE_MODULE=$(CORE) \
	    tb_top.sv $(CORE_SRCS) &&) true

test: all
	cd $(ROOT) && $(PYTHON) -m pytest -q tb/harness/tests

clean:
	rm -rf $(BUILD)

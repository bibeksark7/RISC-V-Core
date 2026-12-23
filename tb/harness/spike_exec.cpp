// Runs single instructions on Spike, for checking the Python instruction model
// of the unit tests (tb/unit/models/rv32_model.py) against it.
//
//   spike_exec < cases > results
//
// Each input line is one case, in hex: the instruction word, x1 to x31, and a
// RAM address and the word to store there first. Spike is reset, the registers
// and the memory word are set, and the instruction is executed at PC. Each
// output line has nine hex fields:
//   trap cause tval next_pc rd rd_value access address size
// cause and tval are 0 without a trap, access is 0 (none), 1 (load) or 2
// (store), and rd is 0 if no register is written.
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>

#include "memory.h"
#include "riscv/mmu.h"
#include "riscv/processor.h"
#include "spike_model.h"

namespace {

constexpr uint32_t RAM_BASE = 0x80000000u, RAM_BYTES = 0x10000u;
constexpr uint32_t PC = RAM_BASE + 0x8000u, HANDLER = RAM_BASE + 0x100u;

int run() {
    auto owned = std::make_unique<Memory>(RAM_BASE, RAM_BYTES);
    Memory &ram = *owned;
    SpikeModel spike(std::move(owned), PC);
    processor_t &proc = spike.proc();
    std::string line;
    for (unsigned n = 1; std::getline(std::cin, line); n++) {
        std::istringstream in(line);
        in >> std::hex;
        uint32_t insn = 0, x = 0, addr = 0, word = 0;
        in >> insn;
        proc.reset();
        proc.put_csr(CSR_MTVEC, HANDLER);
        for (unsigned r = 1; r < 32; r++) {
            in >> x;
            spike.set_xreg(r, x);
        }
        in >> addr >> word;
        if (!in || addr % 4 != 0 || !ram.contains(addr, 4)) {
            std::cerr << "spike_exec: bad input line " << n << "\n";
            return 1;
        }
        ram.write32(addr, word);
        ram.write32(PC, insn);
        ram.write32(PC + 4, 0);  // a long encoding extends into the next word
        proc.get_mmu()->flush_icache();
        spike.set_pc(PC);
        spike.step();

        const state_t &st = *proc.get_state();
        const bool trap = st.log_reg_write.count((CSR_MCAUSE << 4) | 4) != 0 &&
                          st.log_reg_write.count((CSR_MEPC << 4) | 4) != 0;
        unsigned rd = 0;
        for (const auto &w : st.log_reg_write) {
            if ((w.first & 0xF) == 0 && (w.first >> 4) != 0) {
                rd = static_cast<unsigned>(w.first >> 4);
            }
        }
        unsigned access = 0, size = 0;
        uint32_t at = 0;
        if (!trap && !st.log_mem_read.empty()) {
            access = 1;
            at = static_cast<uint32_t>(std::get<0>(st.log_mem_read.front()));
            size = std::get<2>(st.log_mem_read.front());
        } else if (!trap && !st.log_mem_write.empty()) {
            access = 2;
            at = static_cast<uint32_t>(std::get<0>(st.log_mem_write.front()));
            size = std::get<2>(st.log_mem_write.front());
        }
        std::printf("%x %x %x %x %x %x %x %x %x\n", trap ? 1u : 0u,
                    trap ? static_cast<uint32_t>(spike.csr(CSR_MCAUSE)) : 0u,
                    trap ? static_cast<uint32_t>(spike.csr(CSR_MTVAL)) : 0u, spike.pc(), rd,
                    rd != 0 ? spike.xreg(rd) : 0u, access, at, size);
    }
    return 0;
}

}  // namespace

int main() {
    try {
        return run();
    } catch (const std::exception &e) {
        std::cerr << "spike_exec: " << e.what() << "\n";
        return 1;
    }
}

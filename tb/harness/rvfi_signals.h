// The packets on the RVFI port of a Verilated top level whose ports have the standard names.
#ifndef HARNESS_RVFI_SIGNALS_H
#define HARNESS_RVFI_SIGNALS_H

#include <cstdint>
#include <vector>

#include "rvfi.h"
#include "signals.h"

// The valid packets of this cycle in channel order; valid_bits gets one bit for each channel.
template <unsigned NRET, typename Top>
std::vector<RvfiPacket> collect_rvfi(const Top &t, unsigned &valid_bits) {
    std::vector<RvfiPacket> out;
    valid_bits = static_cast<unsigned>(sig_bits(t.rvfi_valid, 0, NRET));
    for (unsigned c = 0; c < NRET; c++) {
        if (!(valid_bits & (1u << c))) {
            continue;
        }
        RvfiPacket p;
        p.channel = c;
        p.order = sig_bits(t.rvfi_order, 64 * c, 64);
        p.insn = static_cast<uint32_t>(sig_bits(t.rvfi_insn, 32 * c, 32));
        p.trap = sig_bits(t.rvfi_trap, c, 1) != 0;
        p.halt = sig_bits(t.rvfi_halt, c, 1) != 0;
        p.intr = sig_bits(t.rvfi_intr, c, 1) != 0;
        p.mode = static_cast<unsigned>(sig_bits(t.rvfi_mode, 2 * c, 2));
        p.ixl = static_cast<unsigned>(sig_bits(t.rvfi_ixl, 2 * c, 2));
        p.rs1_addr = static_cast<unsigned>(sig_bits(t.rvfi_rs1_addr, 5 * c, 5));
        p.rs2_addr = static_cast<unsigned>(sig_bits(t.rvfi_rs2_addr, 5 * c, 5));
        p.rs1_rdata = static_cast<uint32_t>(sig_bits(t.rvfi_rs1_rdata, 32 * c, 32));
        p.rs2_rdata = static_cast<uint32_t>(sig_bits(t.rvfi_rs2_rdata, 32 * c, 32));
        p.rd_addr = static_cast<unsigned>(sig_bits(t.rvfi_rd_addr, 5 * c, 5));
        p.rd_wdata = static_cast<uint32_t>(sig_bits(t.rvfi_rd_wdata, 32 * c, 32));
        p.pc_rdata = static_cast<uint32_t>(sig_bits(t.rvfi_pc_rdata, 32 * c, 32));
        p.pc_wdata = static_cast<uint32_t>(sig_bits(t.rvfi_pc_wdata, 32 * c, 32));
        p.mem_addr = static_cast<uint32_t>(sig_bits(t.rvfi_mem_addr, 32 * c, 32));
        p.mem_rmask = static_cast<unsigned>(sig_bits(t.rvfi_mem_rmask, 4 * c, 4));
        p.mem_wmask = static_cast<unsigned>(sig_bits(t.rvfi_mem_wmask, 4 * c, 4));
        p.mem_rdata = static_cast<uint32_t>(sig_bits(t.rvfi_mem_rdata, 32 * c, 32));
        p.mem_wdata = static_cast<uint32_t>(sig_bits(t.rvfi_mem_wdata, 32 * c, 32));
        unsigned k = 0;
#define RVFI_GET_CSR(name, w)                                                    \
    p.csr[k].rmask = sig_bits(t.rvfi_csr_##name##_rmask, (w) * c, (w));          \
    p.csr[k].wmask = sig_bits(t.rvfi_csr_##name##_wmask, (w) * c, (w));          \
    p.csr[k].rdata = sig_bits(t.rvfi_csr_##name##_rdata, (w) * c, (w));          \
    p.csr[k].wdata = sig_bits(t.rvfi_csr_##name##_wdata, (w) * c, (w));          \
    k++;
        RVFI_CSR_LIST(RVFI_GET_CSR)
#undef RVFI_GET_CSR
        out.push_back(p);
    }
    return out;
}

#endif

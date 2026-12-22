#include "rvfi.h"

#include <cstdio>

#define RVFI_CSR_NAME(name, width) #name,
#define RVFI_CSR_WIDTH(name, width) width,
const std::array<const char *, RVFI_NUM_CSRS> RVFI_CSR_NAMES = {RVFI_CSR_LIST(RVFI_CSR_NAME)};
const std::array<unsigned, RVFI_NUM_CSRS> RVFI_CSR_WIDTHS = {RVFI_CSR_LIST(RVFI_CSR_WIDTH)};
#undef RVFI_CSR_NAME
#undef RVFI_CSR_WIDTH

namespace {

std::string hex32(uint32_t v) {
    char b[9];
    std::snprintf(b, sizeof b, "%08x", v);
    return b;
}

std::string hexw(uint64_t v, unsigned width) {
    char b[17];
    if (width == 64) {
        std::snprintf(b, sizeof b, "%016llx", static_cast<unsigned long long>(v));
    } else {
        std::snprintf(b, sizeof b, "%08llx", static_cast<unsigned long long>(v));
    }
    return b;
}

std::string hex1(unsigned v) {
    char b[3];
    std::snprintf(b, sizeof b, "%x", v & 0xF);
    return b;
}

}  // namespace

std::string format_packet(const RvfiPacket &p) {
    std::string s = "#" + std::to_string(p.order) + " ch" + std::to_string(p.channel);
    s += " pc=" + hex32(p.pc_rdata) + " next=" + hex32(p.pc_wdata) + " insn=" + hex32(p.insn);
    s += " rd=x" + std::to_string(p.rd_addr) + ":" + hex32(p.rd_wdata);
    s += " rs1=x" + std::to_string(p.rs1_addr) + ":" + hex32(p.rs1_rdata);
    s += " rs2=x" + std::to_string(p.rs2_addr) + ":" + hex32(p.rs2_rdata);
    if (p.mem_rmask == 0 && p.mem_wmask == 0) {
        s += " mem=-";
    } else {
        const char *kind = p.mem_wmask == 0 ? "r" : (p.mem_rmask == 0 ? "w" : "rw");
        s += std::string(" mem=") + kind + "@" + hex32(p.mem_addr) + ":" + hex1(p.mem_rmask) + "/" +
             hex1(p.mem_wmask) + ":" + hex32(p.mem_rdata) + "/" + hex32(p.mem_wdata);
    }
    if (p.trap) s += " trap";
    if (p.intr) s += " intr";
    if (p.halt) s += " halt";
    if (p.mode != 3) s += " mode=" + std::to_string(p.mode);
    if (p.ixl != 1) s += " ixl=" + std::to_string(p.ixl);
    for (unsigned i = 0; i < RVFI_NUM_CSRS; i++) {
        const RvfiCsr &c = p.csr[i];
        if (c.rmask == 0 && c.wmask == 0) {
            continue;
        }
        const unsigned w = RVFI_CSR_WIDTHS[i];
        s += std::string(" csr.") + RVFI_CSR_NAMES[i] + "=" + hexw(c.rmask, w) + "/" + hexw(c.wmask, w) + ":" +
             hexw(c.rdata, w) + "/" + hexw(c.wdata, w);
    }
    return s;
}

void RvfiStream::cycle(uint64_t cycle, unsigned valid_bits, unsigned nret, const std::vector<RvfiPacket> &packets) {
    const unsigned all = (nret >= 32) ? ~0u : ((1u << nret) - 1);
    valid_bits &= all;
    // Contiguous from channel 0: valid_bits must be 0b0..01..1.
    if ((valid_bits & (valid_bits + 1)) != 0) {
        char b[16];
        std::snprintf(b, sizeof b, "%x", valid_bits);
        throw RvfiStreamError("cycle " + std::to_string(cycle) + ": valid channels 0x" + b +
                              " are not contiguous from channel 0");
    }
    for (const RvfiPacket &p : packets) {
        if (p.order != next_order_) {
            throw RvfiStreamError("cycle " + std::to_string(cycle) + ": channel " + std::to_string(p.channel) +
                                  " has rvfi_order " + std::to_string(p.order) + ", expected " +
                                  std::to_string(next_order_));
        }
        next_order_++;
        const std::string line = format_packet(p);
        if (history_.size() < HISTORY) {
            history_.push_back(line);
        } else {
            history_[history_pos_] = line;
            history_pos_ = (history_pos_ + 1) % HISTORY;
        }
    }
}

std::vector<std::string> RvfiStream::history() const {
    std::vector<std::string> out;
    for (size_t i = 0; i < history_.size(); i++) {
        out.push_back(history_[(history_pos_ + i) % history_.size()]);
    }
    return out;
}

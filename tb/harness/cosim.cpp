#include "cosim.h"

#include <cstdio>

#include "riscv/encoding.h"
#include "riscv/processor.h"

namespace {

// RVFI CSR index (rvfi.h, RVFI_CSR_LIST order) and address.
enum CsrIndex : unsigned {
    C_MSTATUS,
    C_MISA,
    C_MIE,
    C_MTVEC,
    C_MSCRATCH,
    C_MEPC,
    C_MCAUSE,
    C_MTVAL,
    C_MIP,
    C_MCYCLE,
    C_MINSTRET,
};
constexpr unsigned NUM_CSR32 = 9;  // the 32-bit CSRs come first
constexpr std::array<unsigned, RVFI_NUM_CSRS> CSR_ADDR = {CSR_MSTATUS, CSR_MISA,   CSR_MIE,  CSR_MTVEC,
                                                          CSR_MSCRATCH, CSR_MEPC,   CSR_MCAUSE, CSR_MTVAL,
                                                          CSR_MIP,      CSR_MCYCLE, CSR_MINSTRET};
constexpr uint32_t MRET = 0x30200073u;
constexpr uint64_t ALL64 = ~uint64_t{0};
constexpr uint64_t ALL32 = 0xFFFFFFFFull;

// Decoded Zicsr instruction.
struct CsrInsn {
    bool valid = false;  // a CSR instruction (funct3 != 0, 4)
    unsigned addr = 0, rd = 0, rs1 = 0, funct3 = 0;
    bool writes = false;  // explicit write (rule W1)
};

CsrInsn decode_csr(uint32_t insn) {
    CsrInsn c;
    const unsigned f3 = (insn >> 12) & 7;
    if ((insn & 0x7F) != 0x73 || f3 == 0 || f3 == 4) {
        return c;
    }
    c.valid = true;
    c.funct3 = f3;
    c.addr = insn >> 20;
    c.rd = (insn >> 7) & 0x1F;
    c.rs1 = (insn >> 15) & 0x1F;
    c.writes = (f3 & 3) == 1 || c.rs1 != 0;
    return c;
}

// RVFI CSR index for a CSR address, and which half of a counter it names
// (0 low, 1 high); -1 if the CSR is not on the RVFI port.
int rvfi_index(unsigned addr, unsigned &half) {
    half = 0;
    switch (addr) {
        case CSR_MCYCLEH:
            half = 1;
            return C_MCYCLE;
        case CSR_MINSTRETH:
            half = 1;
            return C_MINSTRET;
        default:
            for (unsigned i = 0; i < RVFI_NUM_CSRS; i++) {
                if (CSR_ADDR[i] == addr) {
                    return static_cast<int>(i);
                }
            }
            return -1;
    }
}

bool is_hpm(unsigned addr, unsigned num_hpm) {
    const unsigned last = 2 + num_hpm;
    auto in = [&](unsigned base) { return addr >= base + 3 && addr <= base + last; };
    return in(CSR_MHPMCOUNTER3 - 3) || in(CSR_MHPMCOUNTER3H - 3) || in(CSR_MHPMEVENT3 - 3);
}

std::string hex(uint64_t v, unsigned digits) {
    char b[24];
    std::snprintf(b, sizeof b, "%0*llx", static_cast<int>(digits), static_cast<unsigned long long>(v));
    return b;
}

// Bytes [0, len) as a mask.
unsigned byte_mask(unsigned len) { return len >= 4 ? 0xF : ((1u << len) - 1); }
uint32_t bit_mask(unsigned mask) {
    uint32_t m = 0;
    for (unsigned i = 0; i < 4; i++) {
        if ((mask >> i) & 1) {
            m |= 0xFFu << (8 * i);
        }
    }
    return m;
}

constexpr reg_t csr_log_key(unsigned addr) { return (static_cast<reg_t>(addr) << 4) | 4; }

}  // namespace

const std::vector<std::string> &Cosim::rules() {
    static const std::vector<std::string> r = {"S1", "S2", "S3", "S4", "S6"};
    return r;
}

Cosim::Cosim(SpikeModel &spike, const CosimOptions &opt, std::ostream &log) : spike_(spike), opt_(opt), log_(log) {
    for (const std::string &r : rules()) {
        sync_counts_[r] = 0;
    }
}

void Cosim::sync(const char *rule, const RvfiPacket &core, const std::string &target, uint64_t core_value,
                 uint64_t spike_value, unsigned digits) {
    log_ << "harness: SYNC " << core.order << " " << hex(core.pc_rdata, 8) << " " << rule << " " << target << " "
         << hex(core_value, digits) << " " << hex(spike_value, digits) << "\n";
    sync_counts_[rule]++;
}

void Cosim::remember(const RvfiPacket &core, const RvfiPacket &spike) {
    core_history_.push_back(format_packet(core));
    spike_history_.push_back(format_packet(spike));
    if (core_history_.size() > HISTORY) {
        core_history_.pop_front();
        spike_history_.pop_front();
    }
}

bool Cosim::check(const RvfiPacket &core) {
    RvfiPacket exp;  // what Spike reports for this instruction
    exp.channel = core.channel;
    exp.order = core.order;

    // ---------------------------------------------------- before the step
    exp.pc_rdata = spike_.pc();
    const bool fetched = spike_.fetch(exp.pc_rdata, exp.insn);
    const CsrInsn ci = fetched ? decode_csr(exp.insn) : CsrInsn{};
    unsigned half = 0;
    const int ci_index = ci.valid ? rvfi_index(ci.addr, half) : -1;
    const bool counter_access = ci_index == C_MCYCLE || ci_index == C_MINSTRET;

    // S1: set Spike's mcycle to the core's value before the instruction.
    // Without the core's value (rmask not set) there is nothing to copy; the
    // missing rmask is then reported by the comparison below (rule R2).
    if (ci_index == C_MCYCLE && enabled("S1") && core.csr[C_MCYCLE].rmask == ALL64) {
        const uint64_t old = spike_.csr(CSR_MCYCLE);
        spike_.set_mcycle(core.csr[C_MCYCLE].rdata);
        sync("S1", core, "mcycle", core.csr[C_MCYCLE].rdata, old, 16);
    }

    std::array<uint64_t, RVFI_NUM_CSRS> before{};
    for (unsigned i = 0; i < RVFI_NUM_CSRS; i++) {
        before[i] = spike_.csr(CSR_ADDR[i]);
    }
    // Source registers: the values are compared, for the numbers the core
    // reports (spec 11.2); x0 reads 0.
    exp.rs1_addr = core.rs1_addr;
    exp.rs2_addr = core.rs2_addr;
    exp.rs1_rdata = spike_.xreg(core.rs1_addr & 0x1F);
    exp.rs2_rdata = spike_.xreg(core.rs2_addr & 0x1F);
    const uint32_t csr_operand = (ci.funct3 & 4) ? ci.rs1 : spike_.xreg(ci.rs1);

    // ------------------------------------------------------------ step
    spike_.set_core_load(core.mem_addr, core.mem_rmask, core.mem_rdata);
    spike_.step();
    const state_t &st = *spike_.proc().get_state();

    exp.pc_wdata = spike_.pc();
    exp.trap = st.log_reg_write.count(csr_log_key(CSR_MCAUSE)) != 0 && st.log_reg_write.count(csr_log_key(CSR_MEPC)) != 0;

    unsigned rd = 0;
    for (const auto &w : st.log_reg_write) {
        if ((w.first & 0xF) == 0 && (w.first >> 4) != 0) {
            rd = static_cast<unsigned>(w.first >> 4);
        }
    }

    std::vector<std::string> diffs;

    // -------------------------------------------------- after the step
    // S2, S3: copy the core's rd into Spike's rd.
    if (ci.valid && !exp.trap && rd != 0) {
        const char *rule = nullptr;
        if (is_hpm(ci.addr, opt_.num_hpm)) {
            rule = "S2";
        } else if (ci.addr == CSR_MARCHID) {
            rule = "S3";
        }
        if (rule != nullptr && enabled(rule)) {
            const uint32_t old = spike_.xreg(rd);
            spike_.set_xreg(rd, core.rd_wdata);
            sync(rule, core, "x" + std::to_string(rd), core.rd_wdata, old, 8);
        }
    }
    // S4: Spike's loads from synced ranges returned the core's data.
    bool synced_load = false;
    for (const SyncedLoad &l : spike_.synced_loads()) {
        synced_load = true;
        if (!l.covered) {
            diffs.push_back("S4: Spike loaded synced address " + hex(l.addr, 8) +
                            " but the core's packet has no load of those bytes");
        } else {
            sync("S4", core, "mem[" + hex(l.addr, 8) + "]", l.core_value, l.spike_value, 2 * l.len);
        }
    }
    // S6: restore misa after an explicit write.
    if (ci.valid && ci.writes && ci.addr == CSR_MISA && !exp.trap && enabled("S6")) {
        const uint32_t core_misa = static_cast<uint32_t>(core.csr[C_MISA].rdata);
        const uint32_t old = static_cast<uint32_t>(spike_.csr(CSR_MISA));
        spike_.proc().put_csr(CSR_MISA, core_misa);
        sync("S6", core, "misa", core_misa, old, 8);
        if (spike_.csr(CSR_MISA) != core_misa) {
            diffs.push_back("S6: Spike does not accept misa = " + hex(core_misa, 8));
        }
    }

    // ------------------------------------------- Spike's expected packet
    if (rd != 0) {
        exp.rd_addr = rd;
        exp.rd_wdata = spike_.xreg(rd);
    }
    if (!st.log_mem_read.empty()) {
        const auto &[addr, value, len] = st.log_mem_read.front();
        (void)value;  // Spike logs 0 for loads; the data is read below
        exp.mem_addr = static_cast<uint32_t>(addr);
        exp.mem_rmask = byte_mask(static_cast<unsigned>(len));
        if (spike_.is_synced(exp.mem_addr, static_cast<unsigned>(len))) {
            exp.mem_rdata = core.mem_rdata & bit_mask(exp.mem_rmask);
        } else if (spike_.ram().contains(exp.mem_addr, len)) {
            for (unsigned i = 0; i < len && i < 4; i++) {
                exp.mem_rdata |= static_cast<uint32_t>(spike_.ram().read8(exp.mem_addr + i)) << (8 * i);
            }
        }
    }
    if (!st.log_mem_write.empty()) {
        const auto &[addr, value, len] = st.log_mem_write.front();
        exp.mem_addr = static_cast<uint32_t>(addr);
        exp.mem_wmask = byte_mask(static_cast<unsigned>(len));
        exp.mem_wdata = static_cast<uint32_t>(value) & bit_mask(exp.mem_wmask);
    }
    if (st.log_mem_read.size() > 1 || st.log_mem_write.size() > 1) {
        diffs.push_back("Spike made more than one load or store for one instruction");
    }

    // CSR fields (spec 10.2).
    for (unsigned i = 0; i < RVFI_NUM_CSRS; i++) {
        RvfiCsr &c = exp.csr[i];
        if (i < NUM_CSR32) {  // R1
            c.rmask = ALL32;
            c.rdata = before[i];
        } else if (counter_access && static_cast<unsigned>(ci_index) == i) {  // R2
            c.rmask = ALL64;
            c.rdata = before[i];
        }
        c.wdata = c.rdata;  // W3: wmask 0
    }
    if (ci.valid && ci.writes && !exp.trap && ci_index >= 0) {  // W1
        RvfiCsr &c = exp.csr[ci_index];
        const unsigned shift = 32 * half;
        const uint32_t old = static_cast<uint32_t>(before[ci_index] >> shift);
        uint32_t value = csr_operand;
        if ((ci.funct3 & 3) == 2) {
            value = old | csr_operand;
        } else if ((ci.funct3 & 3) == 3) {
            value = old & ~csr_operand;
        }
        c.wmask = ALL32 << shift;
        c.wdata = (c.wdata & ~c.wmask) | (static_cast<uint64_t>(value) << shift);
    }
    if (exp.trap || (exp.insn == MRET && fetched)) {  // W2
        const std::vector<unsigned> written =
            exp.trap ? std::vector<unsigned>{C_MEPC, C_MCAUSE, C_MTVAL, C_MSTATUS} : std::vector<unsigned>{C_MSTATUS};
        for (unsigned i : written) {
            exp.csr[i].wmask = ALL32;
            exp.csr[i].wdata = spike_.csr(CSR_ADDR[i]);
        }
    }

    // ------------------------------------------------------ comparison
    auto cmp = [&](const std::string &name, uint64_t c, uint64_t s, unsigned digits) {
        if (c != s) {
            diffs.push_back(name + ": core " + hex(c, digits) + " spike " + hex(s, digits));
        }
    };
    cmp("pc_rdata", core.pc_rdata, exp.pc_rdata, 8);
    cmp("insn", core.insn, exp.insn, 8);
    cmp("pc_wdata", core.pc_wdata, exp.pc_wdata, 8);
    cmp("trap", core.trap, exp.trap, 1);
    cmp("rd_addr", core.rd_addr, exp.rd_addr, 2);
    cmp("rd_wdata", core.rd_wdata, exp.rd_wdata, 8);
    cmp("rs1_rdata", core.rs1_rdata, exp.rs1_rdata, 8);
    cmp("rs2_rdata", core.rs2_rdata, exp.rs2_rdata, 8);
    cmp("mem_rmask", core.mem_rmask, exp.mem_rmask, 1);
    cmp("mem_wmask", core.mem_wmask, exp.mem_wmask, 1);
    if (exp.mem_rmask != 0 || exp.mem_wmask != 0 || core.mem_rmask != 0 || core.mem_wmask != 0) {
        cmp("mem_addr", core.mem_addr, exp.mem_addr, 8);
    }
    const uint32_t wbits = bit_mask(exp.mem_wmask);
    cmp("mem_wdata", core.mem_wdata & wbits, exp.mem_wdata & wbits, 8);
    if (!synced_load) {
        const uint32_t rbits = bit_mask(exp.mem_rmask);
        cmp("mem_rdata", core.mem_rdata & rbits, exp.mem_rdata & rbits, 8);
    }
    for (unsigned i = 0; i < RVFI_NUM_CSRS; i++) {
        const RvfiCsr &c = core.csr[i];
        const RvfiCsr &e = exp.csr[i];
        const unsigned digits = RVFI_CSR_WIDTHS[i] / 4;
        const std::string n = std::string("csr.") + RVFI_CSR_NAMES[i];
        const char *rule_r = i < NUM_CSR32 ? " (R1)" : " (R2)";
        const char *rule_w = e.wmask == 0 ? " (W3)" : (exp.trap || exp.insn == MRET ? " (W2)" : " (W1)");
        cmp(n + ".rmask" + rule_r, c.rmask, e.rmask, digits);
        cmp(n + ".rdata" + rule_r, c.rdata & e.rmask, e.rdata & e.rmask, digits);
        cmp(n + ".wmask" + rule_w, c.wmask, e.wmask, digits);
        cmp(n + ".wdata" + rule_w, c.wdata & e.wmask, e.wdata & e.wmask, digits);
    }

    remember(core, exp);
    compared_++;
    if (diffs.empty()) {
        return true;
    }
    report_.push_back("MISMATCH at #" + std::to_string(core.order) + " ch" + std::to_string(core.channel) +
                      " pc=" + hex(core.pc_rdata, 8) + ":");
    for (const std::string &d : diffs) {
        report_.push_back("  " + d);
    }
    report_.push_back("last " + std::to_string(core_history_.size()) + " packets, core:");
    for (const std::string &l : core_history_) {
        report_.push_back("  " + l);
    }
    report_.push_back("last " + std::to_string(spike_history_.size()) + " packets, spike:");
    for (const std::string &l : spike_history_) {
        report_.push_back("  " + l);
    }
    return false;
}

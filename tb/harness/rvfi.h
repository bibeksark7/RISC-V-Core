// RVFI packets, the trace printer and the stream checks (spec section 10,
// verification plan INF-4).
//
// Trace line format, one line per packet, fields separated by one space:
//   #<order> ch<channel> pc=<pc_rdata> next=<pc_wdata> insn=<insn>
//   rd=x<n>:<rd_wdata> rs1=x<n>:<rs1_rdata> rs2=x<n>:<rs2_rdata>
//   mem=- | mem=<r|w|rw>@<addr>:<rmask>/<wmask>:<rdata>/<wdata>
//   [trap] [intr] [halt] [mode=<m>] [ixl=<x>]
//   [csr.<name>=<rmask>/<wmask>:<rdata>/<wdata> ...]
// Values are lowercase hex without a prefix: 8 digits for 32-bit values, 16
// for counter CSRs, 1 digit for memory masks. The bracketed flags appear only
// when set or when different from the M1 values (mode 3, ixl 1). A CSR is
// printed only when its rmask or wmask is nonzero. The stub sequence generator
// (stub/make_seq.py) writes expected traces in the same format.
//
// Stream checks (each a fatal harness error): within a cycle, valid channels
// are contiguous from channel 0; `rvfi_order` starts at 0 and increases by
// exactly one from packet to packet, in channel order. Packets are passed on in
// channel order, so channel 0 is always processed first.
#ifndef HARNESS_RVFI_H
#define HARNESS_RVFI_H

#include <array>
#include <cstdint>
#include <ostream>
#include <stdexcept>
#include <string>
#include <vector>

// CSRs on the RVFI port (spec 10.1), in port order. The last two are 64 bits.
#define RVFI_CSR_LIST(X)                                                                                        \
    X(mstatus, 32) X(misa, 32) X(mie, 32) X(mtvec, 32) X(mscratch, 32) X(mepc, 32) X(mcause, 32) X(mtval, 32) \
        X(mip, 32) X(mcycle, 64) X(minstret, 64)

constexpr unsigned RVFI_NUM_CSRS = 11;
extern const std::array<const char *, RVFI_NUM_CSRS> RVFI_CSR_NAMES;
extern const std::array<unsigned, RVFI_NUM_CSRS> RVFI_CSR_WIDTHS;

struct RvfiCsr {
    uint64_t rmask = 0, wmask = 0, rdata = 0, wdata = 0;
};

struct RvfiPacket {
    unsigned channel = 0;
    uint64_t order = 0;
    uint32_t insn = 0;
    bool trap = false, halt = false, intr = false;
    unsigned mode = 3, ixl = 1;
    unsigned rs1_addr = 0, rs2_addr = 0, rd_addr = 0;
    uint32_t rs1_rdata = 0, rs2_rdata = 0, rd_wdata = 0;
    uint32_t pc_rdata = 0, pc_wdata = 0;
    uint32_t mem_addr = 0;
    unsigned mem_rmask = 0, mem_wmask = 0;
    uint32_t mem_rdata = 0, mem_wdata = 0;
    std::array<RvfiCsr, RVFI_NUM_CSRS> csr{};
};

std::string format_packet(const RvfiPacket &p);

class RvfiStreamError : public std::runtime_error {
  public:
    using std::runtime_error::runtime_error;
};

// Checks the packet stream and keeps the last packets for error reports.
class RvfiStream {
  public:
    // valid: one bit per channel for this cycle; packets: the valid ones, in
    // channel order. Throws RvfiStreamError on a rule violation.
    void cycle(uint64_t cycle, unsigned valid_bits, unsigned nret, const std::vector<RvfiPacket> &packets);

    uint64_t retired() const { return next_order_; }
    std::vector<std::string> history() const;

  private:
    static constexpr size_t HISTORY = 32;
    uint64_t next_order_ = 0;
    std::vector<std::string> history_;
    size_t history_pos_ = 0;
};

#endif

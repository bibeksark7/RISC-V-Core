// Lockstep co-simulation checker (spec sections 10.2 and 11, verification
// plan INF-5 to INF-7).
//
// For every RVFI packet, in order, the checker:
//   1. applies rule S1 (before the step) when the instruction addresses
//      mcycle or mcycleh;
//   2. records Spike's values before the step: PC, instruction word, source
//      registers and the RVFI CSRs;
//   3. steps Spike once; rule S4 acts during the step (SpikeModel);
//   4. applies the rules that act after the step: S2, S3, S6;
//   5. builds the packet Spike would have reported and compares the core's
//      packet with it, field by field, as listed in spec 11.2.
// Every override is logged as one line, "SYNC <order> <pc> <rule> <target>
// <core value> <spike value>", and counted per rule.
//
// The instruction that decides the rules (CSR address, explicit write) is
// Spike's: if the core reports a different instruction word, that is itself
// the mismatch.
//
// A rule can be disabled (for tests only), to show that a run needs it.
#ifndef HARNESS_COSIM_H
#define HARNESS_COSIM_H

#include <array>
#include <cstdint>
#include <deque>
#include <map>
#include <ostream>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include "rvfi.h"
#include "spike_model.h"

struct CosimOptions {
    // Implemented custom counters: mhpmcounter3 .. mhpmcounter(2 + num_hpm)
    // and the matching mhpmevent registers (spec 5.2, rule S2).
    unsigned num_hpm = 6;
    std::set<std::string> disabled_rules;  // e.g. "S1"
};

class Cosim {
  public:
    Cosim(SpikeModel &spike, const CosimOptions &opt, std::ostream &log);

    // Checks one packet; returns false on a mismatch (see report()).
    bool check(const RvfiPacket &core);

    // The mismatch report: the differing fields, then the last packets of
    // both traces. Empty while everything matches.
    const std::vector<std::string> &report() const { return report_; }

    // Packets compared, and how many of them are traps: those instructions did
    // not retire.
    uint64_t compared() const { return compared_; }
    uint64_t traps() const { return traps_; }
    const std::map<std::string, uint64_t> &sync_counts() const { return sync_counts_; }

    static const std::vector<std::string> &rules();

  private:
    bool enabled(const char *rule) const { return opt_.disabled_rules.count(rule) == 0; }
    void sync(const char *rule, const RvfiPacket &core, const std::string &target, uint64_t core_value,
              uint64_t spike_value, unsigned digits);

    SpikeModel &spike_;
    CosimOptions opt_;
    std::ostream &log_;
    uint64_t compared_ = 0;
    uint64_t traps_ = 0;
    std::map<std::string, uint64_t> sync_counts_;
    static constexpr size_t HISTORY = 32;
    std::deque<std::pair<RvfiPacket, RvfiPacket>> history_;  // the core's and Spike's
    std::vector<std::string> report_;
};

#endif

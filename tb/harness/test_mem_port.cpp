// Unit test of the memory port model (verification plan INF-2).
//
// 1. Random traffic: a requester that follows the core's side of the protocol
//    (spec 3.3) issues random reads and writes under several ready and latency
//    profiles. It keeps a reference memory and checks every response: in
//    request order, exactly one per request, correct data, none lost. It also
//    checks that the profiles really exercise stalls, every in-flight count up
//    to the limit, and the configured latency range.
// 2. Broken model: the same traffic against the model with each deliberate
//    fault (reordered, dropped, duplicated, corrupted responses). The checks
//    in part 1 must report every one.
// 3. Broken requester: directed protocol violations (request changed or
//    withdrawn while stalled, too many requests in flight, misaligned address,
//    wrong strobes, write on the instruction port, access outside RAM). The
//    model must reject every one with the right message.
//
// 0. Memory::contains on its edges, including lengths that would wrap.
//
// Prints one PASS or FAIL line per case; exits 1 if any case fails.
#include <algorithm>
#include <array>
#include <cstdio>
#include <deque>
#include <functional>
#include <iostream>
#include <optional>
#include <random>
#include <string>
#include <vector>

#include "mem_port.h"
#include "memory.h"

namespace {

constexpr uint32_t BASE = 0x80000000u;
constexpr uint32_t SIZE = 4096;

int failures = 0;

void report(bool ok, const std::string &name, const std::string &detail) {
    std::cout << (ok ? "PASS  " : "FAIL  ") << name << (detail.empty() ? "" : ": " + detail) << "\n";
    if (!ok) {
        failures++;
    }
}

struct Expected {
    std::array<uint32_t, 4> data{};
    unsigned words = 1;
    uint64_t accept_cycle = 0;
};

struct TrafficResult {
    std::vector<std::string> errors;
    uint64_t requests = 0, responses = 0, stalls = 0;
    std::vector<uint64_t> inflight_seen;  // cycles with N requests in flight, requester's count
    unsigned lat_lo = ~0u, lat_hi = 0;
};

// Random traffic against one port. The requester never exceeds the limit and
// holds a stalled request unchanged.
TrafficResult run_traffic(MemPortConfig cfg, uint64_t seed, uint64_t cycles, double valid_prob) {
    Memory mem(BASE, SIZE), ref(BASE, SIZE);
    std::mt19937_64 rng(seed ^ 0x9E3779B97F4A7C15ull);
    for (uint32_t a = BASE; a < BASE + SIZE; a += 4) {
        const uint32_t v = static_cast<uint32_t>(rng());
        mem.write32(a, v);
        ref.write32(a, v);
    }
    MemPort port(cfg, mem, seed);
    TrafficResult r;
    r.inflight_seen.assign(cfg.max_outstanding + 2, 0);
    std::deque<Expected> pending;
    MemRequest cur;
    bool holding = false;
    const unsigned block = 4 * cfg.data_words;

    auto error = [&](uint64_t c, const std::string &msg) {
        if (r.errors.size() < 5) {
            r.errors.push_back("cycle " + std::to_string(c) + ": " + msg);
        }
    };

    const uint64_t drain_limit = cycles + 1000;
    for (uint64_t c = 0; c < drain_limit; c++) {
        const bool issuing = c < cycles;
        if (!issuing && pending.empty() && !holding) {
            break;
        }
        port.begin_cycle(c);
        const MemResponse &rsp = port.response();
        if (rsp.valid) {
            r.responses++;
            if (pending.empty()) {
                error(c, "response with no request in flight");
            } else {
                const Expected &e = pending.front();
                for (unsigned w = 0; w < e.words; w++) {
                    if (rsp.data[w] != e.data[w]) {
                        char b[96];
                        std::snprintf(b, sizeof b, "response word %u is %08x, expected %08x", w, rsp.data[w],
                                      e.data[w]);
                        error(c, b);
                        break;
                    }
                }
                const unsigned lat = static_cast<unsigned>(c - e.accept_cycle);
                r.lat_lo = std::min(r.lat_lo, lat);
                r.lat_hi = std::max(r.lat_hi, lat);
                pending.pop_front();
            }
        }
        const size_t inflight = pending.size();

        if (!holding && issuing && inflight < cfg.max_outstanding &&
            std::bernoulli_distribution(valid_prob)(rng)) {
            cur = MemRequest{};
            cur.valid = true;
            if (!cfg.writable) {
                cur.addr = BASE + block * static_cast<uint32_t>(rng() % (SIZE / block));
            } else {
                cur.size = static_cast<unsigned>(rng() % 3);
                const unsigned bytes = 1u << cur.size;
                cur.addr = BASE + bytes * static_cast<uint32_t>(rng() % (SIZE / bytes));
                cur.we = (rng() % 2) == 0;
                if (cur.we) {
                    cur.wdata = static_cast<uint32_t>(rng());
                    cur.wstrb = ((1u << bytes) - 1) << (cur.addr & 3);
                }
            }
        } else if (!holding) {
            cur = MemRequest{};
        }

        std::optional<MemAccepted> acc;
        try {
            acc = port.end_cycle(cur);
        } catch (const MemPortError &e) {
            error(c, std::string("model rejected a valid request: ") + e.what());
            break;
        }
        if (cur.valid && !acc) {
            r.stalls++;
            holding = true;
        }
        if (acc) {
            holding = false;
            r.requests++;
            Expected e;
            e.accept_cycle = c;
            if (!cfg.writable) {
                e.words = cfg.data_words;
                for (unsigned w = 0; w < cfg.data_words; w++) {
                    e.data[w] = ref.read32(cur.addr + 4 * w);
                }
            } else if (cur.we) {
                ref.write_strobed(cur.addr & ~3u, cur.wdata, cur.wstrb);
                e.data[0] = 0;
                e.words = 0;  // a write response carries no data
            } else {
                e.data[0] = ref.read32(cur.addr & ~3u);
            }
            pending.push_back(e);
            cur = MemRequest{};
        }
        // Requests in flight across this clock edge.
        r.inflight_seen[std::min<size_t>(pending.size(), r.inflight_seen.size() - 1)]++;
    }
    if (!pending.empty()) {
        error(drain_limit, std::to_string(pending.size()) + " responses never arrived");
    }
    if (r.responses != r.requests) {
        error(drain_limit, std::to_string(r.requests) + " requests but " + std::to_string(r.responses) + " responses");
    }
    // Final memory must match the reference (no lost or misplaced writes).
    for (uint32_t a = BASE; a < BASE + SIZE; a += 4) {
        if (mem.read32(a) != ref.read32(a)) {
            char b[80];
            std::snprintf(b, sizeof b, "memory at %08x is %08x, expected %08x", a, mem.read32(a), ref.read32(a));
            error(drain_limit, b);
            break;
        }
    }
    return r;
}

struct Profile {
    const char *name;
    double ready;
    unsigned lat_min, lat_max;
    double valid;
};

const Profile PROFILES[] = {
    {"ready 1.0, latency 1", 1.0, 1, 1, 1.0},
    {"ready 0.5, latency 1-4", 0.5, 1, 4, 0.8},
    {"ready 0.2, latency 3-12", 0.2, 3, 12, 0.9},
    {"ready 0.9, latency 1-8", 0.9, 1, 8, 0.5},
};

// Memory::contains on its edges, including lengths whose sum with the address
// would wrap a 64-bit integer.
void part0_memory_bounds() {
    const Memory mem(BASE, SIZE);
    const uint64_t huge = ~uint64_t{0};
    const struct {
        uint32_t addr;
        uint64_t len;
        bool want;
        const char *name;
    } cases[] = {
        {BASE, SIZE, true, "whole region"},
        {BASE, SIZE + 1ull, false, "one byte too long"},
        {BASE + SIZE - 1, 1, true, "last byte"},
        {BASE + SIZE, 0, true, "empty range at the end"},
        {BASE + SIZE, 1, false, "first byte past the end"},
        {BASE - 1, 1, false, "byte below the region"},
        {BASE + 8, huge - 7, false, "length 2^64 - 8 (sum wraps)"},
        {BASE + 1, huge, false, "length 2^64 - 1"},
        {0xFFFFFFFFu, 2, false, "address 2^32 - 1"},
    };
    for (const auto &c : cases) {
        const bool got = mem.contains(c.addr, c.len);
        report(got == c.want, std::string("memory bounds: ") + c.name, got ? "inside" : "outside");
    }
}

void part1_random_traffic() {
    struct Port {
        const char *name;
        unsigned words;
        bool writable;
    };
    const Port ports[] = {{"dmem", 1, true}, {"imem x1", 1, false}, {"imem x2", 2, false}, {"imem x4", 4, false}};
    for (const Port &p : ports) {
        for (const Profile &pr : PROFILES) {
            MemPortConfig cfg;
            cfg.name = p.name;
            cfg.data_words = p.words;
            cfg.writable = p.writable;
            cfg.max_outstanding = 2;
            cfg.ready_prob = pr.ready;
            cfg.lat_min = pr.lat_min;
            cfg.lat_max = pr.lat_max;
            const TrafficResult r = run_traffic(cfg, 1234, 20000, pr.valid);
            std::string detail = std::to_string(r.requests) + " requests, " + std::to_string(r.stalls) +
                                 " stall cycles, latency " + std::to_string(r.lat_lo) + "-" +
                                 std::to_string(r.lat_hi) + ", cycles by in-flight count at the clock edge:";
            for (size_t n = 0; n < r.inflight_seen.size(); n++) {
                detail += " " + std::to_string(n) + "=" + std::to_string(r.inflight_seen[n]);
            }
            std::vector<std::string> problems = r.errors;
            // Coverage of the profile itself.
            if (r.requests < 1000) problems.push_back("too few requests");
            if (pr.ready < 1.0 && r.stalls == 0) problems.push_back("no stall seen");
            if (pr.ready == 1.0 && r.stalls != 0) problems.push_back("stall with ready always high");
            // With latency 1 a response always frees its slot before the next
            // acceptance, so only one request can be in flight.
            const unsigned reachable = pr.lat_max > 1 ? cfg.max_outstanding : 1;
            for (unsigned n = 1; n <= reachable; n++) {
                if (r.inflight_seen[n] == 0) problems.push_back("never " + std::to_string(n) + " in flight");
            }
            if (r.inflight_seen[cfg.max_outstanding + 1] != 0) problems.push_back("limit exceeded");
            if (r.lat_lo < pr.lat_min) problems.push_back("response faster than lat_min");
            if (r.lat_hi < pr.lat_max) problems.push_back("lat_max never reached");
            std::string why;
            for (const std::string &s : problems) why += (why.empty() ? "" : "; ") + s;
            report(problems.empty(), std::string("traffic ") + p.name + ", " + pr.name,
                   problems.empty() ? detail : why + " (" + detail + ")");
        }
    }
}

void part2_broken_model() {
    const std::pair<MemPortFault, const char *> faults[] = {{MemPortFault::Reorder, "reordered responses"},
                                                            {MemPortFault::Drop, "dropped responses"},
                                                            {MemPortFault::Duplicate, "duplicated responses"},
                                                            {MemPortFault::Corrupt, "corrupted data"}};
    for (auto [fault, name] : faults) {
        for (bool writable : {true, false}) {
            MemPortConfig cfg;
            cfg.name = writable ? "dmem" : "imem";
            cfg.writable = writable;
            cfg.data_words = writable ? 1 : 2;
            cfg.ready_prob = 0.6;
            cfg.lat_min = 1;
            cfg.lat_max = 5;
            cfg.fault = fault;
            const TrafficResult r = run_traffic(cfg, 99, 5000, 0.8);
            report(!r.errors.empty(), std::string("checks catch ") + name + " on " + cfg.name,
                   r.errors.empty() ? "fault not detected" : "detected: " + r.errors.front());
        }
    }
}

// Run `script` (one request per cycle) against a port and expect MemPortError
// whose message contains `want`, with bus_error() == `bus`.
void expect_reject(const std::string &name, MemPortConfig cfg, const std::vector<MemRequest> &script,
                   double ready_prob, const std::string &want, bool bus) {
    Memory mem(BASE, SIZE);
    cfg.ready_prob = ready_prob;
    MemPort port(cfg, mem, 7);
    try {
        for (size_t c = 0; c < script.size(); c++) {
            port.begin_cycle(c);
            port.end_cycle(script[c]);
        }
    } catch (const MemPortError &e) {
        const std::string msg = e.what();
        const bool ok = msg.find(want) != std::string::npos && e.bus_error() == bus;
        report(ok, "model rejects " + name, msg);
        return;
    }
    report(false, "model rejects " + name, "no error raised");
}

// Run `script` and expect no error; `name` describes the accepted case.
void expect_accept(const std::string &name, MemPortConfig cfg, const std::vector<MemRequest> &script,
                   size_t want_in_flight) {
    Memory mem(BASE, SIZE);
    cfg.ready_prob = 1.0;
    MemPort port(cfg, mem, 7);
    try {
        for (size_t c = 0; c < script.size(); c++) {
            port.begin_cycle(c);
            port.end_cycle(script[c]);
        }
    } catch (const MemPortError &e) {
        report(false, "model accepts " + name, e.what());
        return;
    }
    report(port.in_flight() == want_in_flight, "model accepts " + name,
           std::to_string(port.in_flight()) + " in flight after the last cycle");
}

MemRequest rd(uint32_t addr, unsigned size = 2) {
    MemRequest r;
    r.valid = true;
    r.addr = addr;
    r.size = size;
    return r;
}

MemRequest wr(uint32_t addr, unsigned size, uint32_t data, unsigned strb) {
    MemRequest r = rd(addr, size);
    r.we = true;
    r.wdata = data;
    r.wstrb = strb;
    return r;
}

void part3_broken_requester() {
    MemPortConfig d;
    d.name = "dmem";
    d.lat_min = 50;
    d.lat_max = 50;
    MemPortConfig i = d;
    i.name = "imem";
    i.writable = false;
    i.data_words = 2;

    // With ready probability 1e-9 every request stalls.
    const double never = 1e-9;
    expect_reject("address changed while stalled", d, {rd(BASE), rd(BASE + 4)}, never, "changed while stalled",
                  false);
    expect_reject("data changed while stalled", d, {wr(BASE, 2, 1, 0xF), wr(BASE, 2, 2, 0xF)}, never,
                  "changed while stalled", false);
    expect_reject("request withdrawn while stalled", d, {rd(BASE), MemRequest{}}, never, "withdrawn while stalled",
                  false);
    expect_reject("three requests in flight with limit 2", d, {rd(BASE), rd(BASE + 4), rd(BASE + 8)}, 1.0,
                  "more than 2 requests in flight", false);

    // Latency 2, limit 2: requests in cycles 0 and 1 fill both slots; in cycle 2
    // the first response is presented and frees its slot, so a third request in
    // that cycle is within the limit (spec 3.3). With latency 3 nothing is
    // presented in cycle 2 and the same script exceeds the limit.
    MemPortConfig lat2 = d;
    lat2.lat_min = lat2.lat_max = 2;
    expect_accept("a request at the limit in the cycle a response frees a slot", lat2,
                  {rd(BASE), rd(BASE + 4), rd(BASE + 8)}, 2);
    MemPortConfig lat3 = d;
    lat3.lat_min = lat3.lat_max = 3;
    expect_reject("a request at the limit when no response frees a slot", lat3,
                  {rd(BASE), rd(BASE + 4), rd(BASE + 8)}, 1.0, "more than 2 requests in flight", false);
    expect_reject("misaligned word access", d, {rd(BASE + 2, 2)}, 1.0, "not aligned to its size", false);
    expect_reject("misaligned half access", d, {rd(BASE + 1, 1)}, 1.0, "not aligned to its size", false);
    expect_reject("byte write with a word strobe", d, {wr(BASE + 1, 0, 0, 0xF)}, 1.0, "do not match size", false);
    expect_reject("half write with a strobe on the wrong lanes", d, {wr(BASE + 2, 1, 0, 0x3)}, 1.0,
                  "do not match size", false);
    expect_reject("data access below RAM", d, {rd(BASE - 4)}, 1.0, "bus error", true);
    expect_reject("data access past RAM", d, {wr(BASE + SIZE, 2, 0, 0xF)}, 1.0, "bus error", true);
    expect_reject("write on the instruction port", i, {wr(BASE, 2, 0, 0xF)}, 1.0, "write request on a read-only",
                  false);
    expect_reject("fetch address not block aligned", i, {rd(BASE + 4)}, 1.0, "not aligned to the 8-byte block",
                  false);
    expect_reject("fetch block past RAM", i, {rd(BASE + SIZE)}, 1.0, "bus error", true);
}

}  // namespace

int main() {
    part0_memory_bounds();
    part1_random_traffic();
    part2_broken_model();
    part3_broken_requester();
    std::cout << (failures == 0 ? "ALL PASS" : std::to_string(failures) + " FAILED") << "\n";
    return failures == 0 ? 0 : 1;
}

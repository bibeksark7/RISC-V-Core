// Memory model for one core memory port (spec section 3.3), with random
// back-pressure and response delays (verification plan INF-2, MEM-2).
//
// Cycle protocol, driven by the harness once per clock cycle:
//   1. begin_cycle(): the model decides `ready` and whether a response is
//      presented this cycle. Both are independent of the request, so there is
//      no combinational path from the core's request to `ready`.
//   2. The harness drives ready() and response() into the core and evaluates
//      the core with the clock low.
//   3. end_cycle(request): the harness passes the core's request outputs. A
//      presented response is consumed (the core always accepts it). A request
//      with valid && ready is accepted and performed on the memory at once,
//      and its response is queued with a random latency in [lat_min, lat_max].
//
// A request is in flight from its acceptance until its response is presented.
// A response frees its slot in the cycle it is presented, so the limit applies
// to the count after that cycle's response and acceptance (spec 3.3): a core at
// the limit may issue in the cycle it receives a response.
//
// Responses return in request order, one per request. Because requests are
// performed at acceptance and responses are in order, a write is visible to
// every request accepted after it, on either port (spec 3.3).
//
// The model checks the core's side of the protocol and throws MemPortError on:
// a request that changes or is withdrawn while stalled; more than
// max_outstanding requests in flight; a misaligned address; write strobes that
// do not match the size and address; a write on the instruction port. An
// address outside RAM throws MemPortError with bus_error() set: the PMA check
// in the core must have stopped it (spec section 2), so it is a fatal harness
// error, and `rsp_err` is never driven.
#ifndef HARNESS_MEM_PORT_H
#define HARNESS_MEM_PORT_H

#include <array>
#include <cstdint>
#include <deque>
#include <optional>
#include <random>
#include <stdexcept>
#include <string>

#include "memory.h"

class MemPortError : public std::runtime_error {
  public:
    MemPortError(const std::string &msg, bool bus_error) : std::runtime_error(msg), bus_error_(bus_error) {}
    bool bus_error() const { return bus_error_; }

  private:
    bool bus_error_;
};

// Deliberate model faults, used only by the model's own unit test to show that
// its checks catch a broken memory (verification plan principle: every checker
// is tested).
enum class MemPortFault { None, Reorder, Drop, Duplicate, Corrupt };

struct MemPortConfig {
    std::string name = "mem";
    unsigned data_words = 1;  // response width in 32-bit words (FETCH_WIDTH on imem)
    bool writable = true;     // false for the instruction port
    unsigned max_outstanding = 2;
    double ready_prob = 1.0;  // probability that ready is high in a cycle
    unsigned lat_min = 1;     // cycles from acceptance to response, >= 1
    unsigned lat_max = 1;
    MemPortFault fault = MemPortFault::None;
};

struct MemRequest {
    bool valid = false;
    uint32_t addr = 0;
    bool we = false;
    unsigned size = 2;  // 0 byte, 1 half, 2 word (data port only)
    uint32_t wdata = 0;
    unsigned wstrb = 0;

    bool operator==(const MemRequest &o) const {
        return valid == o.valid && addr == o.addr && we == o.we && size == o.size && wdata == o.wdata &&
               wstrb == o.wstrb;
    }
};

struct MemResponse {
    bool valid = false;
    std::array<uint32_t, 4> data{};  // data[0] is the lowest address
};

struct MemAccepted {
    MemRequest req;
};

struct MemPortStats {
    uint64_t requests = 0;
    uint64_t stall_cycles = 0;           // valid && !ready
    std::array<uint64_t, 9> occupancy{};  // cycles with N requests in flight (N clipped to 8)
};

class MemPort {
  public:
    MemPort(const MemPortConfig &cfg, Memory &mem, uint64_t seed);

    void begin_cycle(uint64_t cycle);
    bool ready() const { return ready_; }
    const MemResponse &response() const { return rsp_; }
    std::optional<MemAccepted> end_cycle(const MemRequest &req);

    size_t in_flight() const { return queue_.size(); }
    const MemPortStats &stats() const { return stats_; }

  private:
    struct Pending {
        uint64_t due;
        MemResponse rsp;
    };

    MemResponse perform(const MemRequest &req);
    void check_request(const MemRequest &req) const;
    [[noreturn]] void fail(const std::string &msg, bool bus = false) const;

    MemPortConfig cfg_;
    Memory &mem_;
    std::mt19937_64 rng_;
    uint64_t cycle_ = 0;
    bool ready_ = false;
    MemResponse rsp_;
    std::deque<Pending> queue_;
    MemRequest stalled_;  // request seen with valid && !ready last cycle
    bool was_stalled_ = false;
    std::optional<MemResponse> replay_;  // Duplicate fault: a response presented twice
    bool rsp_is_replay_ = false;
    uint64_t rsp_count_ = 0;
    MemPortStats stats_;
};

#endif

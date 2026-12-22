#include "mem_port.h"

#include <sstream>

namespace {

std::string hex(uint64_t v) {
    std::ostringstream s;
    s << "0x" << std::hex << v;
    return s.str();
}

}  // namespace

MemPort::MemPort(const MemPortConfig &cfg, Memory &mem, uint64_t seed) : cfg_(cfg), mem_(mem), rng_(seed) {
    if (cfg_.lat_min < 1 || cfg_.lat_max < cfg_.lat_min) {
        throw std::invalid_argument(cfg_.name + ": latency range must satisfy 1 <= min <= max");
    }
    if (cfg_.data_words < 1 || cfg_.data_words > 4 || (cfg_.data_words & (cfg_.data_words - 1)) != 0) {
        throw std::invalid_argument(cfg_.name + ": data_words must be 1, 2 or 4");
    }
    if (cfg_.ready_prob <= 0.0 || cfg_.ready_prob > 1.0) {
        throw std::invalid_argument(cfg_.name + ": ready probability must be in (0, 1]");
    }
}

void MemPort::fail(const std::string &msg, bool bus) const {
    throw MemPortError(cfg_.name + ": cycle " + std::to_string(cycle_) + ": " + msg, bus);
}

void MemPort::begin_cycle(uint64_t cycle) {
    cycle_ = cycle;
    ready_ = std::bernoulli_distribution(cfg_.ready_prob)(rng_);
    rsp_ = MemResponse{};
    rsp_is_replay_ = false;
    if (replay_) {
        rsp_ = *replay_;
        rsp_is_replay_ = true;
    } else if (!queue_.empty() && queue_.front().due <= cycle_) {
        rsp_ = queue_.front().rsp;
        if (cfg_.fault == MemPortFault::Corrupt && rsp_count_ % 7 == 3) {
            rsp_.data[0] ^= 1u;
        }
    }
    stats_.occupancy[queue_.size() < 8 ? queue_.size() : 8]++;
}

void MemPort::check_request(const MemRequest &req) const {
    if (!cfg_.writable && req.we) {
        fail("write request on a read-only port");
    }
    if (!cfg_.writable) {
        const uint32_t block = 4 * cfg_.data_words;
        if (req.addr % block != 0) {
            fail("address " + hex(req.addr) + " is not aligned to the " + std::to_string(block) + "-byte block");
        }
        if (!mem_.contains(req.addr, block)) {
            fail("bus error: fetch block at " + hex(req.addr) + " is outside RAM", true);
        }
        return;
    }
    if (req.size > 2) {
        fail("invalid size " + std::to_string(req.size));
    }
    const unsigned bytes = 1u << req.size;
    if (req.addr % bytes != 0) {
        fail("address " + hex(req.addr) + " is not aligned to its size (" + std::to_string(bytes) + " bytes)");
    }
    if (req.we) {
        const unsigned want = ((1u << bytes) - 1) << (req.addr & 3);
        if (req.wstrb != want) {
            fail("write strobes " + hex(req.wstrb) + " do not match size " + std::to_string(req.size) +
                 " at " + hex(req.addr) + " (expected " + hex(want) + ")");
        }
    }
    if (!mem_.contains(req.addr, bytes)) {
        fail("bus error: access at " + hex(req.addr) + " is outside RAM", true);
    }
}

MemResponse MemPort::perform(const MemRequest &req) {
    MemResponse rsp;
    rsp.valid = true;
    if (!cfg_.writable) {
        for (unsigned i = 0; i < cfg_.data_words; i++) {
            rsp.data[i] = mem_.read32(req.addr + 4 * i);
        }
    } else if (req.we) {
        mem_.write_strobed(req.addr & ~3u, req.wdata, req.wstrb);
    } else {
        rsp.data[0] = mem_.read32(req.addr & ~3u);
    }
    return rsp;
}

std::optional<MemAccepted> MemPort::end_cycle(const MemRequest &req) {
    if (req.valid && !ready_) {
        stats_.stall_cycles++;
    }
    if (was_stalled_ && !(req == stalled_)) {
        fail(req.valid ? "request changed while stalled (valid && !ready)" : "request withdrawn while stalled");
    }

    // Consume the response presented this cycle.
    if (rsp_.valid) {
        rsp_count_++;
        if (rsp_is_replay_) {
            replay_.reset();
        } else {
            queue_.pop_front();
            if (cfg_.fault == MemPortFault::Duplicate && rsp_count_ % 5 == 2) {
                replay_ = rsp_;  // present the same response again next cycle
            }
        }
    }

    std::optional<MemAccepted> accepted;
    if (req.valid && ready_) {
        check_request(req);
        Pending p{cycle_ + std::uniform_int_distribution<unsigned>(cfg_.lat_min, cfg_.lat_max)(rng_), perform(req)};
        stats_.requests++;
        const bool drop = cfg_.fault == MemPortFault::Drop && stats_.requests % 6 == 4;
        if (!drop) {
            // Keep responses in order: a response is never due before the one ahead of it.
            if (!queue_.empty() && p.due < queue_.back().due) {
                p.due = queue_.back().due;
            }
            queue_.push_back(p);
            if (cfg_.fault == MemPortFault::Reorder && queue_.size() >= 2 && stats_.requests % 4 == 0) {
                std::swap(queue_[queue_.size() - 1].rsp, queue_[queue_.size() - 2].rsp);
            }
        }
        accepted = MemAccepted{req};
        // The response presented this cycle has already been popped above, so
        // its slot is free for this request (spec 3.3).
        if (queue_.size() > cfg_.max_outstanding) {
            fail("more than " + std::to_string(cfg_.max_outstanding) + " requests in flight");
        }
    }

    was_stalled_ = req.valid && !ready_;
    stalled_ = req;
    return accepted;
}

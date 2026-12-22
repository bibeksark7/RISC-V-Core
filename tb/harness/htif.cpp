#include "htif.h"

#include <sstream>

namespace {

constexpr uint64_t SYS_WRITE = 64;
constexpr uint64_t STDOUT_FD = 1;
constexpr unsigned BLOCK_BYTES = 8 * 8;

std::string hex(uint64_t v) {
    std::ostringstream s;
    s << "0x" << std::hex << v;
    return s.str();
}

}  // namespace

Htif::Htif(Memory &mem, uint32_t tohost, uint32_t fromhost, std::ostream &console)
    : mem_(mem), tohost_(tohost), fromhost_(fromhost), console_(console) {}

void Htif::set_error(const std::string &msg) {
    if (state_ == State::Running) {
        state_ = State::Error;
        error_ = msg;
    }
}

void Htif::on_write(uint32_t addr, unsigned wstrb) {
    if (state_ != State::Running || (addr & ~3u) != tohost_ || (wstrb & 0xF) == 0) {
        return;
    }
    const uint32_t low = mem_.read32(tohost_);
    if (low == 0) {
        return;
    }
    const uint32_t high = mem_.read32(tohost_ + 4);
    if (high != 0) {
        set_error("unsupported HTIF device command: tohost = " + hex((static_cast<uint64_t>(high) << 32) | low));
        return;
    }
    if (low & 1u) {
        state_ = State::Exited;
        exit_code_ = low >> 1;
        return;
    }
    syscall(low);
}

void Htif::syscall(uint32_t block) {
    if (block % 8 != 0 || !mem_.contains(block, BLOCK_BYTES)) {
        set_error("HTIF syscall block at " + hex(block) + " is misaligned or outside RAM");
        return;
    }
    const uint64_t num = mem_.read64(block), fd = mem_.read64(block + 8);
    const uint64_t buf = mem_.read64(block + 16), len = mem_.read64(block + 24);
    if (num != SYS_WRITE) {
        set_error("unsupported HTIF syscall " + std::to_string(num));
        return;
    }
    if (fd != STDOUT_FD) {
        set_error("HTIF write to unsupported file descriptor " + std::to_string(fd));
        return;
    }
    if (buf > UINT32_MAX || !mem_.contains(static_cast<uint32_t>(buf), len)) {
        set_error("HTIF write buffer [" + hex(buf) + ", +" + hex(len) + ") is outside RAM");
        return;
    }
    for (uint64_t i = 0; i < len; i++) {
        console_.put(static_cast<char>(mem_.read8(static_cast<uint32_t>(buf + i))));
    }
    console_.flush();
    mem_.write64(tohost_, 0);
    mem_.write64(fromhost_, 1);
}

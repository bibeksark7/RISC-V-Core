// Host side of the host-target interface (spec section 6, verification plan
// INF-3).
//
// The harness calls on_write() after the data-port model has performed a
// write. A write that touches the low word of `tohost` and leaves it nonzero is
// a command; the high word is read from memory at that moment:
//   - high word nonzero: device command, not supported -> error;
//   - low bit 1: exit with code (low word >> 1);
//   - otherwise: the low word is the address of a syscall block of eight
//     64-bit words (number, a0, a1, a2, ...). Only write (64) to fd 1 is
//     supported; the bytes go to the console. The harness then clears
//     `tohost` and writes 1 to `fromhost`.
// Any other syscall, a block or buffer outside RAM, or another fd is an error.
#ifndef HARNESS_HTIF_H
#define HARNESS_HTIF_H

#include <cstdint>
#include <ostream>
#include <string>

#include "memory.h"

class Htif {
  public:
    enum class State { Running, Exited, Error };

    Htif(Memory &mem, uint32_t tohost, uint32_t fromhost, std::ostream &console);

    void on_write(uint32_t addr, unsigned wstrb);

    // True if a write with these byte strobes touches the low word of tohost.
    bool is_command_write(uint32_t addr, unsigned wstrb) const {
        return (addr & ~3u) == tohost_ && (wstrb & 0xF) != 0;
    }

    State state() const { return state_; }
    uint32_t exit_code() const { return exit_code_; }
    const std::string &error() const { return error_; }

  private:
    void syscall(uint32_t block);
    void set_error(const std::string &msg);

    Memory &mem_;
    uint32_t tohost_, fromhost_;
    std::ostream &console_;
    State state_ = State::Running;
    uint32_t exit_code_ = 0;
    std::string error_;
};

#endif

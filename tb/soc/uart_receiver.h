// A serial receiver for the output pin of the system on chip (spec section 2.4).
//
// It looks only at the level of the line, once in every clock cycle. A byte is a start bit 0, eight
// data bits from bit 0 on, and a stop bit 1. Transmitter and receiver have the same clock here, so
// every bit must have exactly its length: a level that changes inside a bit is an error, and so is a
// stop bit that is 0.
#ifndef SOC_UART_RECEIVER_H
#define SOC_UART_RECEIVER_H

#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string>

class UartError : public std::runtime_error {
  public:
    using std::runtime_error::runtime_error;
};

class UartReceiver {
  public:
    // One clock cycle. bit_cycles is the length of a bit for a byte that starts now. Returns the
    // byte in the last cycle of its stop bit.
    std::optional<uint8_t> cycle(bool level, uint32_t bit_cycles) {
        if (!receiving_) {
            if (level) {
                return std::nullopt;
            }
            receiving_ = true;
            bit_cycles_ = bit_cycles;
            position_ = 0;
            value_ = 0;
        }
        const uint32_t bit = position_ / bit_cycles_;
        if (position_ % bit_cycles_ == 0) {
            level_ = level;
            if (bit >= 1 && bit <= 8) {
                value_ |= static_cast<unsigned>(level) << (bit - 1);
            } else if (bit == 9 && !level) {
                fail("the stop bit is 0");
            }
        } else if (level != level_) {
            fail("the line changes in cycle " + std::to_string(position_ % bit_cycles_) + " of " +
                 std::to_string(bit_cycles_) + " of bit " + std::to_string(bit));
        }
        if (++position_ < 10 * bit_cycles_) {
            return std::nullopt;
        }
        receiving_ = false;
        count_++;
        return static_cast<uint8_t>(value_);
    }

    bool idle() const { return !receiving_; }

  private:
    [[noreturn]] void fail(const std::string &what) const {
        throw UartError("UART: byte " + std::to_string(count_) + ": " + what);
    }

    bool receiving_ = false, level_ = true;
    uint32_t bit_cycles_ = 0, position_ = 0;
    unsigned value_ = 0;
    uint64_t count_ = 0;
};

#endif

// Bit access to Verilated port members of any width.
//
// Verilator represents a port of up to 8/16/32/64 bits as an unsigned integer
// and a wider one as VlWide<N> (an array of 32-bit words, word 0 holding the
// least significant bits). These helpers read and write a bit range the same
// way for both, so the harness works for every NRET and FETCH_WIDTH.
#ifndef HARNESS_SIGNALS_H
#define HARNESS_SIGNALS_H

#include <cstdint>
#include <type_traits>

template <typename T>
uint32_t sig_word(const T &v, unsigned w) {
    if constexpr (std::is_integral_v<T>) {
        return (32 * w < 8 * sizeof(T)) ? static_cast<uint32_t>(static_cast<uint64_t>(v) >> (32 * w)) : 0;
    } else {
        return v[w];
    }
}

// Bits [lsb, lsb + width) of v, width <= 64.
template <typename T>
uint64_t sig_bits(const T &v, unsigned lsb, unsigned width) {
    uint64_t r = 0;
    for (unsigned i = 0; i < width;) {
        const unsigned pos = lsb + i, off = pos % 32;
        const unsigned take = (32 - off < width - i) ? 32 - off : width - i;
        const uint64_t chunk = (static_cast<uint64_t>(sig_word(v, pos / 32)) >> off) & ((uint64_t{1} << take) - 1);
        r |= chunk << i;
        i += take;
    }
    return r;
}

// Set 32-bit word w of v (the port must be at least 32 * (w + 1) bits wide).
template <typename T>
void sig_set_word(T &v, unsigned w, uint32_t value) {
    if constexpr (std::is_integral_v<T>) {
        static_assert(sizeof(T) >= 4, "port narrower than 32 bits");
        const uint64_t mask = uint64_t{0xFFFFFFFF} << (32 * w);
        v = static_cast<T>((static_cast<uint64_t>(v) & ~mask) | (static_cast<uint64_t>(value) << (32 * w)));
    } else {
        v[w] = value;
    }
}

#endif

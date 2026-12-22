#include "memory.h"

#include <cassert>

Memory::Memory(uint32_t base, uint32_t size) : base_(base), bytes_(size, 0) {
    assert(static_cast<uint64_t>(base) + size <= (uint64_t{1} << 32));
}

bool Memory::contains(uint32_t addr, uint64_t len) const {
    return addr >= base_ && static_cast<uint64_t>(addr) + len <= static_cast<uint64_t>(base_) + bytes_.size();
}

uint8_t Memory::read8(uint32_t addr) const {
    assert(contains(addr, 1));
    return bytes_[offset(addr)];
}

uint32_t Memory::read32(uint32_t addr) const {
    uint32_t v = 0;
    for (unsigned i = 0; i < 4; i++) {
        v |= static_cast<uint32_t>(read8(addr + i)) << (8 * i);
    }
    return v;
}

uint64_t Memory::read64(uint32_t addr) const {
    return static_cast<uint64_t>(read32(addr)) | (static_cast<uint64_t>(read32(addr + 4)) << 32);
}

void Memory::write8(uint32_t addr, uint8_t value) {
    assert(contains(addr, 1));
    bytes_[offset(addr)] = value;
}

void Memory::write32(uint32_t addr, uint32_t value) {
    for (unsigned i = 0; i < 4; i++) {
        write8(addr + i, static_cast<uint8_t>(value >> (8 * i)));
    }
}

void Memory::write64(uint32_t addr, uint64_t value) {
    write32(addr, static_cast<uint32_t>(value));
    write32(addr + 4, static_cast<uint32_t>(value >> 32));
}

void Memory::write_strobed(uint32_t word_addr, uint32_t word, unsigned strb) {
    for (unsigned i = 0; i < 4; i++) {
        if (strb & (1u << i)) {
            write8(word_addr + i, static_cast<uint8_t>(word >> (8 * i)));
        }
    }
}

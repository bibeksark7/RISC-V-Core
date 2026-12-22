// Flat RAM backing store shared by the instruction and data ports.
//
// The harness models one RAM region (spec section 2). Every access is checked
// against it; callers decide what an out-of-range access means (the ELF loader
// rejects the file, the memory ports report a bus error).
#ifndef HARNESS_MEMORY_H
#define HARNESS_MEMORY_H

#include <cstdint>
#include <vector>

class Memory {
  public:
    Memory(uint32_t base, uint32_t size);

    uint32_t base() const { return base_; }
    uint32_t size() const { return static_cast<uint32_t>(bytes_.size()); }

    // True if [addr, addr + len) lies inside the region. len may be 0 and may
    // be any 64-bit value; the check cannot overflow.
    bool contains(uint32_t addr, uint64_t len) const;

    // All accessors require contains() for the accessed range.
    uint8_t read8(uint32_t addr) const;
    uint32_t read32(uint32_t addr) const;  // little endian, any alignment
    uint64_t read64(uint32_t addr) const;
    void write8(uint32_t addr, uint8_t value);
    void write32(uint32_t addr, uint32_t value);
    void write64(uint32_t addr, uint64_t value);
    // Write the bytes of `word` selected by `strb` to the aligned word at `addr`.
    void write_strobed(uint32_t word_addr, uint32_t word, unsigned strb);
    // Pointer to the byte at `addr`, for a reference model that accesses RAM
    // directly. Requires contains(addr, 1); valid while the Memory lives.
    uint8_t *host_ptr(uint32_t addr);

  private:
    size_t offset(uint32_t addr) const { return static_cast<size_t>(addr - base_); }

    uint32_t base_;
    std::vector<uint8_t> bytes_;
};

#endif

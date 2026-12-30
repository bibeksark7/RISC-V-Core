// ELF loader for test programs (verification plan INF-1).
//
// Accepts only what the core can run: a 32-bit little-endian RISC-V
// executable whose loadable segments lie entirely in RAM, whose entry point is
// the reset PC, and which defines the HTIF symbols `tohost` and `fromhost`
// (spec section 6: 8-byte aligned, in RAM, not overlapping). Anything else is
// rejected with an ElfError that says why.
#ifndef HARNESS_ELF_LOADER_H
#define HARNESS_ELF_LOADER_H

#include <cstdint>
#include <stdexcept>
#include <string>
#include <vector>

#include "memory.h"

class ElfError : public std::runtime_error {
  public:
    using std::runtime_error::runtime_error;
};

struct ElfSegment {
    uint32_t addr;    // physical load address (p_paddr)
    uint32_t filesz;  // bytes copied from the file
    uint32_t memsz;   // bytes occupied in memory; the rest is zero-filled
};

struct ElfImage {
    uint32_t entry = 0;
    uint32_t tohost = 0;
    uint32_t fromhost = 0;
    std::vector<ElfSegment> segments;
};

// Load `path` into `mem`. `reset_pc` is the address the core starts at. A program for the
// system on chip has no HTIF symbols; `htif` is then false, and they are not looked for.
ElfImage load_elf(const std::string &path, Memory &mem, uint32_t reset_pc, bool htif = true);

#endif

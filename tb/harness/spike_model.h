// Spike as the reference model for lockstep co-simulation (spec section 11.1).
//
// The harness constructs Spike's processor directly and is its only memory
// system (Spike's `simif_t`). There is no device tree, boot ROM, debug module,
// CLINT, PLIC or UART: Spike sees RAM, of exactly the core's size, and nothing
// else, so every access outside RAM faults on Spike as it does on the core,
// and `mip` reads 0.
//
// Spike has its own copy of RAM, loaded from the same ELF as the core's. Its
// stores change only that copy.
//
// Synced regions (rule S4) are byte ranges inside RAM, here the HTIF words.
// Spike accesses every page that holds one through the device path below, so
// that, inside a synced range:
//   - a load returns the core's data for that packet (set_core_load), and the
//     access is recorded for the sync log;
//   - a store is not applied to Spike's RAM (it is still compared, from
//     Spike's commit log);
// An I/O region (add_io), outside RAM, behaves like a synced range, and Spike cannot fetch from it.
// Only the testbench of the system on chip has one;
// and, outside the synced ranges on those pages, accesses behave like RAM.
//
// Values Spike keeps sign-extended to 64 bits (registers, the PC, CSRs) are
// returned as 32-bit values by the accessors here.
#ifndef HARNESS_SPIKE_MODEL_H
#define HARNESS_SPIKE_MODEL_H

#include <cstdint>
#include <cstdio>
#include <map>
#include <memory>
#include <string>
#include <vector>

#include "memory.h"
#include "riscv/cfg.h"
#include "riscv/simif.h"

class processor_t;

// One load by Spike from a synced range (rule S4).
struct SyncedLoad {
    uint32_t addr = 0;
    unsigned len = 0;
    bool covered = false;  // the core's packet has a load covering these bytes
    uint32_t core_value = 0;
    uint32_t spike_value = 0;  // what Spike's own RAM copy holds
};

class SpikeModel : public simif_t {
  public:
    // ram: Spike's RAM, already loaded with the program; its size must be a
    // multiple of 4 KiB (Spike's page size).
    SpikeModel(std::unique_ptr<Memory> ram, uint32_t reset_pc);
    ~SpikeModel() override;
    SpikeModel(const SpikeModel &) = delete;
    SpikeModel &operator=(const SpikeModel &) = delete;

    // Adds a synced range. Call before the first step.
    void add_synced(uint32_t addr, uint32_t len);
    // Adds an I/O region outside RAM. Call before the first step.
    void add_io(uint32_t addr, uint32_t len);
    bool is_synced(uint32_t addr, unsigned len) const;

    // The core's load for the packet about to be stepped (rmask 0: none).
    void set_core_load(uint32_t addr, unsigned rmask, uint32_t rdata);
    const std::vector<SyncedLoad> &synced_loads() const { return synced_loads_; }

    // Clears Spike's commit log and the synced-load record, then executes one
    // instruction (or takes one trap).
    void step();

    processor_t &proc() { return *proc_; }
    const Memory &ram() const { return *ram_; }

    uint32_t pc() const;
    void set_pc(uint32_t pc);
    uint32_t xreg(unsigned n) const;
    void set_xreg(unsigned n, uint32_t value);
    // CSR value without side effects; the counters as 64-bit values.
    uint64_t csr(unsigned addr) const;
    // Instruction word at the PC, or false if fetching it faults.
    bool fetch(uint32_t pc, uint32_t &insn);

    // Sets the 64-bit mcycle without marking it as written by software, so an
    // explicit write by the next instruction still suppresses its increment
    // (rule S1).
    void set_mcycle(uint64_t value);

    // simif_t
    char *addr_to_mem(reg_t paddr) override;
    bool mmio_fetch(reg_t paddr, size_t len, uint8_t *bytes) override;
    bool mmio_load(reg_t paddr, size_t len, uint8_t *bytes) override;
    bool mmio_store(reg_t paddr, size_t len, const uint8_t *bytes) override;
    void proc_reset(unsigned) override {}
    const cfg_t &get_cfg() const override { return cfg_; }
    const std::map<size_t, processor_t *> &get_harts() const override { return harts_; }
    const char *get_symbol(uint64_t) override { return nullptr; }

  private:
    struct Range {
        uint32_t addr, len;
    };
    bool page_is_device(uint32_t page) const;
    bool ram_access(reg_t paddr, size_t len) const;
    bool io_access(reg_t paddr, size_t len) const;
    void load_synced(uint32_t addr, size_t len, uint8_t *bytes);

    std::unique_ptr<Memory> ram_;
    cfg_t cfg_;
    FILE *log_ = nullptr;
    std::unique_ptr<processor_t> proc_;
    std::map<size_t, processor_t *> harts_;
    std::vector<Range> synced_;
    std::vector<Range> io_;
    uint32_t core_load_addr_ = 0;
    unsigned core_load_rmask_ = 0;
    uint32_t core_load_rdata_ = 0;
    std::vector<SyncedLoad> synced_loads_;
};

#endif

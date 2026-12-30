#include "spike_model.h"

#include <cstring>
#include <iostream>
#include <stdexcept>

#include "riscv/mmu.h"
#include "riscv/processor.h"
#include "riscv/trap.h"

namespace {

constexpr uint32_t PAGE = 4096;

// Spike's configuration: the flags of reports/spike_csr_map.txt (spec 11.1).
constexpr const char *ISA = "rv32im_zicsr_zifencei";
constexpr const char *PRIV = "m";

uint32_t lo32(reg_t v) { return static_cast<uint32_t>(v); }

reg_t sext32(uint32_t v) { return static_cast<reg_t>(static_cast<int64_t>(static_cast<int32_t>(v))); }

}  // namespace

SpikeModel::SpikeModel(std::unique_ptr<Memory> ram, uint32_t reset_pc) : ram_(std::move(ram)) {
    if (ram_->size() % PAGE != 0 || ram_->base() % PAGE != 0) {
        throw std::invalid_argument("co-simulation needs RAM base and size to be multiples of 4 KiB");
    }
    debug_mmu = nullptr;
    cfg_.isa = ISA;
    cfg_.priv = PRIV;
    cfg_.pmpregions = 0;
    cfg_.trigger_count = 0;
    cfg_.wfi_as_nop = true;
    cfg_.mem_layout = {mem_cfg_t(ram_->base(), ram_->size())};
    cfg_.hartids = {0};
    // Spike prints its commit log to this file; the harness reads the log
    // from Spike's state instead.
    log_ = std::fopen("/dev/null", "w");
    if (log_ == nullptr) {
        throw std::runtime_error("cannot open /dev/null for Spike's commit log");
    }
    proc_ = std::make_unique<processor_t>(ISA, PRIV, &cfg_, this, 0, false, log_, std::cerr);
    harts_[0] = proc_.get();
    // The commit log records register, CSR and memory writes and memory reads
    // for each instruction; it also keeps loads and stores off Spike's fast
    // path, so every data access is logged.
    proc_->enable_log_commits();
    set_pc(reset_pc);
}

SpikeModel::~SpikeModel() {
    proc_.reset();
    if (log_ != nullptr) {
        std::fclose(log_);
    }
}

void SpikeModel::add_synced(uint32_t addr, uint32_t len) {
    if (!ram_->contains(addr, len)) {
        throw std::invalid_argument("synced range is not inside RAM");
    }
    synced_.push_back({addr, len});
    // Pages already mapped through Spike's TLB would bypass the device path.
    proc_->get_mmu()->flush_tlb();
    proc_->get_mmu()->flush_icache();
}

void SpikeModel::add_io(uint32_t addr, uint32_t len) {
    const uint64_t end = static_cast<uint64_t>(addr) + len;
    const uint64_t ram_end = static_cast<uint64_t>(ram_->base()) + ram_->size();
    if (addr < ram_end && end > ram_->base()) {
        throw std::invalid_argument("I/O region overlaps RAM");
    }
    io_.push_back({addr, len});
}

namespace {

template <typename Ranges>
bool inside(const Ranges &ranges, uint64_t addr, uint64_t len) {
    for (const auto &r : ranges) {
        if (addr >= r.addr && addr + len <= static_cast<uint64_t>(r.addr) + r.len) {
            return true;
        }
    }
    return false;
}

}  // namespace

bool SpikeModel::io_access(reg_t paddr, size_t len) const {
    return paddr <= UINT32_MAX && inside(io_, paddr, len);
}

bool SpikeModel::is_synced(uint32_t addr, unsigned len) const {
    return inside(synced_, addr, len) || inside(io_, addr, len);
}

bool SpikeModel::page_is_device(uint32_t page) const {
    for (const Range &r : synced_) {
        const uint32_t first = r.addr / PAGE * PAGE;
        const uint32_t last = (r.addr + r.len - 1) / PAGE * PAGE;
        if (page >= first && page <= last) {
            return true;
        }
    }
    return false;
}

bool SpikeModel::ram_access(reg_t paddr, size_t len) const {
    return paddr <= UINT32_MAX && ram_->contains(static_cast<uint32_t>(paddr), len);
}

void SpikeModel::set_core_load(uint32_t addr, unsigned rmask, uint32_t rdata) {
    core_load_addr_ = addr;
    core_load_rmask_ = rmask;
    core_load_rdata_ = rdata;
}

void SpikeModel::step() {
    state_t *s = proc_->get_state();
    s->log_reg_write.clear();
    s->log_mem_read.clear();
    s->log_mem_write.clear();
    synced_loads_.clear();
    proc_->step(1);
}

uint32_t SpikeModel::pc() const { return lo32(proc_->get_state()->pc); }

void SpikeModel::set_pc(uint32_t pc) { proc_->get_state()->pc = pc; }

uint32_t SpikeModel::xreg(unsigned n) const { return lo32(proc_->get_state()->XPR[n]); }

void SpikeModel::set_xreg(unsigned n, uint32_t value) { proc_->get_state()->XPR.write(n, sext32(value)); }

uint64_t SpikeModel::csr(unsigned addr) const {
    state_t *s = proc_->get_state();
    if (addr == CSR_MCYCLE) {
        return s->mcycle->read();
    }
    if (addr == CSR_MINSTRET) {
        return s->minstret->read();
    }
    return lo32(proc_->get_csr(static_cast<int>(addr)));
}

bool SpikeModel::fetch(uint32_t pc, uint32_t &insn) {
    try {
        insn = lo32(proc_->get_mmu()->load_insn(pc).insn.bits());
        return true;
    } catch (const trap_t &) {
        insn = 0;
        return false;
    }
}

void SpikeModel::set_mcycle(uint64_t value) {
    wide_counter_csr_t &c = *proc_->get_state()->mcycle;
    // write() marks the counter as written, which would suppress the increment
    // of the next instruction; bump(0) clears that mark without counting.
    c.write(value);
    c.bump(0);
}

char *SpikeModel::addr_to_mem(reg_t paddr) {
    // Only whole RAM pages without a synced range are handed to Spike as
    // plain memory; everything else goes through mmio_*.
    if (paddr > UINT32_MAX) {
        return nullptr;
    }
    const uint32_t page = static_cast<uint32_t>(paddr) / PAGE * PAGE;
    if (!ram_->contains(page, PAGE) || page_is_device(page)) {
        return nullptr;
    }
    return reinterpret_cast<char *>(ram_->host_ptr(static_cast<uint32_t>(paddr)));
}

bool SpikeModel::mmio_fetch(reg_t paddr, size_t len, uint8_t *bytes) {
    if (!ram_access(paddr, len)) {
        return false;
    }
    std::memcpy(bytes, ram_->host_ptr(static_cast<uint32_t>(paddr)), len);
    return true;
}

bool SpikeModel::mmio_load(reg_t paddr, size_t len, uint8_t *bytes) {
    if (io_access(paddr, len)) {
        std::memset(bytes, 0, len);
        load_synced(static_cast<uint32_t>(paddr), len, bytes);
        return true;
    }
    if (!ram_access(paddr, len)) {
        return false;
    }
    const uint32_t addr = static_cast<uint32_t>(paddr);
    std::memcpy(bytes, ram_->host_ptr(addr), len);
    if (is_synced(addr, static_cast<unsigned>(len))) {
        load_synced(addr, len, bytes);
    }
    return true;
}

// Rule S4: replaces what Spike would load, in bytes, by the core's data for these bytes.
void SpikeModel::load_synced(uint32_t addr, size_t len, uint8_t *bytes) {
    SyncedLoad l;
    l.addr = addr;
    l.len = static_cast<unsigned>(len);
    for (size_t i = 0; i < len && i < 4; i++) {
        l.spike_value |= static_cast<uint32_t>(bytes[i]) << (8 * i);
    }
    l.covered = core_load_rmask_ != 0 && len <= 4;
    for (size_t i = 0; l.covered && i < len; i++) {
        const uint64_t lane = static_cast<uint64_t>(addr) + i - core_load_addr_;
        l.covered = lane < 4 && ((core_load_rmask_ >> lane) & 1) != 0;
    }
    if (l.covered) {
        for (size_t i = 0; i < len; i++) {
            const unsigned lane = static_cast<unsigned>(addr + i - core_load_addr_);
            bytes[i] = static_cast<uint8_t>(core_load_rdata_ >> (8 * lane));
            l.core_value |= static_cast<uint32_t>(bytes[i]) << (8 * i);
        }
    }
    synced_loads_.push_back(l);
}

bool SpikeModel::mmio_store(reg_t paddr, size_t len, const uint8_t *bytes) {
    if (io_access(paddr, len)) {
        return true;
    }
    if (!ram_access(paddr, len)) {
        return false;
    }
    const uint32_t addr = static_cast<uint32_t>(paddr);
    // Rule S4: a store to a synced range is compared (Spike's commit log
    // records it) but not applied.
    if (!is_synced(addr, static_cast<unsigned>(len))) {
        std::memcpy(ram_->host_ptr(addr), bytes, len);
    }
    return true;
}

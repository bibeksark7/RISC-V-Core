#include "elf_loader.h"

#include <cstring>
#include <fstream>
#include <iterator>
#include <sstream>

namespace {

// ELF constants (System V ABI, RISC-V psABI).
constexpr unsigned EI_CLASS = 4, EI_DATA = 5, EI_VERSION = 6;
constexpr uint8_t ELFCLASS32 = 1, ELFDATA2LSB = 1, EV_CURRENT = 1;
constexpr uint16_t ET_EXEC = 2, EM_RISCV = 243;
constexpr uint32_t PT_LOAD = 1, SHT_SYMTAB = 2;
constexpr size_t EHDR_SIZE = 52, PHDR_SIZE = 32, SHDR_SIZE = 40, SYM_SIZE = 16;

std::string hex(uint64_t v) {
    std::ostringstream s;
    s << "0x" << std::hex << v;
    return s.str();
}

// Bounds-checked little-endian reader over the whole file.
class Reader {
  public:
    explicit Reader(std::vector<uint8_t> data) : data_(std::move(data)) {}

    size_t size() const { return data_.size(); }

    bool has(uint64_t off, uint64_t len) const { return off <= data_.size() && len <= data_.size() - off; }

    void need(uint64_t off, uint64_t len, const char *what) const {
        if (!has(off, len)) {
            throw ElfError(std::string("truncated file: ") + what + " lies outside the file");
        }
    }

    uint8_t u8(uint64_t off) const { return data_[off]; }
    uint16_t u16(uint64_t off) const { return static_cast<uint16_t>(data_[off] | (data_[off + 1] << 8)); }
    uint32_t u32(uint64_t off) const {
        return static_cast<uint32_t>(data_[off]) | (static_cast<uint32_t>(data_[off + 1]) << 8) |
               (static_cast<uint32_t>(data_[off + 2]) << 16) | (static_cast<uint32_t>(data_[off + 3]) << 24);
    }
    const uint8_t *ptr(uint64_t off) const { return data_.data() + off; }

    // NUL-terminated string at `off`, which must end inside [lo, hi).
    std::string cstr(uint64_t off, uint64_t lo, uint64_t hi) const {
        if (off < lo || off >= hi) {
            throw ElfError("symbol name offset outside the string table");
        }
        const void *end = std::memchr(data_.data() + off, 0, hi - off);
        if (end == nullptr) {
            throw ElfError("unterminated symbol name");
        }
        return std::string(reinterpret_cast<const char *>(data_.data() + off));
    }

  private:
    std::vector<uint8_t> data_;
};

void check_header(const Reader &r) {
    if (r.size() < EHDR_SIZE || std::memcmp(r.ptr(0), "\x7f" "ELF", 4) != 0) {
        throw ElfError("not an ELF file");
    }
    if (r.u8(EI_CLASS) != ELFCLASS32) {
        throw ElfError("not a 32-bit ELF file (EI_CLASS " + std::to_string(r.u8(EI_CLASS)) + ")");
    }
    if (r.u8(EI_DATA) != ELFDATA2LSB) {
        throw ElfError("not a little-endian ELF file");
    }
    if (r.u8(EI_VERSION) != EV_CURRENT || r.u32(20) != EV_CURRENT) {
        throw ElfError("unknown ELF version");
    }
    if (r.u16(16) != ET_EXEC) {
        throw ElfError("not an executable (e_type " + std::to_string(r.u16(16)) + ")");
    }
    if (r.u16(18) != EM_RISCV) {
        throw ElfError("not a RISC-V file (e_machine " + std::to_string(r.u16(18)) + ")");
    }
}

void load_segments(const Reader &r, Memory &mem, ElfImage &img) {
    const uint32_t phoff = r.u32(28);
    const uint16_t phentsize = r.u16(42), phnum = r.u16(44);
    if (phnum == 0) {
        throw ElfError("no program headers");
    }
    if (phentsize != PHDR_SIZE) {
        throw ElfError("unexpected program header size " + std::to_string(phentsize));
    }
    r.need(phoff, static_cast<uint64_t>(phnum) * PHDR_SIZE, "program header table");

    for (unsigned i = 0; i < phnum; i++) {
        const uint64_t ph = phoff + static_cast<uint64_t>(i) * PHDR_SIZE;
        if (r.u32(ph) != PT_LOAD) {
            continue;
        }
        const uint32_t offset = r.u32(ph + 4), paddr = r.u32(ph + 12);
        const uint32_t filesz = r.u32(ph + 16), memsz = r.u32(ph + 20);
        if (memsz == 0) {
            continue;
        }
        if (filesz > memsz) {
            throw ElfError("segment " + std::to_string(i) + " has p_filesz > p_memsz");
        }
        r.need(offset, filesz, "segment data");
        if (!mem.contains(paddr, memsz)) {
            throw ElfError("segment " + std::to_string(i) + " [" + hex(paddr) + ", " +
                           hex(static_cast<uint64_t>(paddr) + memsz) + ") is not inside RAM [" +
                           hex(mem.base()) + ", " + hex(static_cast<uint64_t>(mem.base()) + mem.size()) + ")");
        }
        for (uint32_t b = 0; b < memsz; b++) {
            mem.write8(paddr + b, b < filesz ? r.u8(offset + b) : 0);
        }
        img.segments.push_back({paddr, filesz, memsz});
    }
    if (img.segments.empty()) {
        throw ElfError("no loadable segments");
    }
}

// Find the global definitions of `tohost` and `fromhost` in the symbol table.
void find_htif_symbols(const Reader &r, ElfImage &img) {
    const uint32_t shoff = r.u32(32);
    const uint16_t shentsize = r.u16(46), shnum = r.u16(48);
    if (shnum == 0) {
        throw ElfError("no section headers, so no symbol table");
    }
    if (shentsize != SHDR_SIZE) {
        throw ElfError("unexpected section header size " + std::to_string(shentsize));
    }
    r.need(shoff, static_cast<uint64_t>(shnum) * SHDR_SIZE, "section header table");

    bool have_symtab = false, have_to = false, have_from = false;
    for (unsigned i = 0; i < shnum; i++) {
        const uint64_t sh = shoff + static_cast<uint64_t>(i) * SHDR_SIZE;
        if (r.u32(sh + 4) != SHT_SYMTAB) {
            continue;
        }
        have_symtab = true;
        const uint32_t off = r.u32(sh + 16), size = r.u32(sh + 20), link = r.u32(sh + 24);
        if (link >= shnum) {
            throw ElfError("symbol table links to a missing string table");
        }
        const uint64_t strsh = shoff + static_cast<uint64_t>(link) * SHDR_SIZE;
        const uint32_t stroff = r.u32(strsh + 16), strsize = r.u32(strsh + 20);
        r.need(off, size, "symbol table");
        r.need(stroff, strsize, "string table");

        for (uint64_t s = off; s + SYM_SIZE <= static_cast<uint64_t>(off) + size; s += SYM_SIZE) {
            const uint32_t name = r.u32(s), value = r.u32(s + 4);
            const uint8_t bind = r.u8(s + 12) >> 4;
            const uint16_t shndx = r.u16(s + 14);
            if (name == 0 || shndx == 0 || bind != 1 /* STB_GLOBAL */) {
                continue;
            }
            const std::string n = r.cstr(static_cast<uint64_t>(stroff) + name, stroff,
                                         static_cast<uint64_t>(stroff) + strsize);
            if (n == "tohost" || n == "fromhost") {
                bool &have = (n == "tohost") ? have_to : have_from;
                uint32_t &slot = (n == "tohost") ? img.tohost : img.fromhost;
                if (have && slot != value) {
                    throw ElfError("symbol " + n + " defined twice");
                }
                have = true;
                slot = value;
            }
        }
    }
    if (!have_symtab) {
        throw ElfError("no symbol table");
    }
    if (!have_to) {
        throw ElfError("symbol tohost not found");
    }
    if (!have_from) {
        throw ElfError("symbol fromhost not found");
    }
}

void check_htif_symbols(const ElfImage &img, const Memory &mem) {
    for (auto [name, addr] : {std::pair<const char *, uint32_t>{"tohost", img.tohost}, {"fromhost", img.fromhost}}) {
        if (addr % 8 != 0) {
            throw ElfError(std::string(name) + " at " + hex(addr) + " is not 8-byte aligned");
        }
        if (!mem.contains(addr, 8)) {
            throw ElfError(std::string(name) + " at " + hex(addr) + " is not in RAM");
        }
    }
    if (img.tohost == img.fromhost) {
        throw ElfError("tohost and fromhost overlap");
    }
}

}  // namespace

ElfImage load_elf(const std::string &path, Memory &mem, uint32_t reset_pc, bool htif) {
    std::ifstream f(path, std::ios::binary);
    if (!f) {
        throw ElfError("cannot open " + path);
    }
    Reader r{std::vector<uint8_t>{std::istreambuf_iterator<char>(f), std::istreambuf_iterator<char>()}};

    check_header(r);
    ElfImage img;
    img.entry = r.u32(24);
    if (img.entry != reset_pc) {
        throw ElfError("entry point " + hex(img.entry) + " is not the reset PC " + hex(reset_pc));
    }
    if (htif) {
        find_htif_symbols(r, img);
        check_htif_symbols(img, mem);
    }
    load_segments(r, mem, img);
    return img;
}

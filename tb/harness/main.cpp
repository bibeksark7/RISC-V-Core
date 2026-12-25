// Test harness: runs a program on the core under test (spec sections 3, 6,
// 10 and 11, verification plan INF-1 to INF-11).
//
//   Vtb [options] <program.elf> [+plusargs for the simulation]
//
// The ELF is loaded into a RAM model shared by the instruction and data
// ports. Each port has its own memory model with random back-pressure and
// response delays. HTIF commands written to `tohost` end the run or print to
// the console. After the exit command the run goes on until the RVFI packet of
// the exit store has been checked, because a core may write a store before it
// reports it (spec section 6). Every RVFI packet is checked (channel and order rules) and can
// be written to a trace file. Unless --no-cosim is given, Spike runs in
// lockstep and every packet is compared with it (cosim.h).
//
// Output: program console output on stdout; harness messages on stderr, each
// starting with "harness:"; the RVFI trace in the --trace file.
//
// Exit status:
//   0  the program exited with code 0 (pass)
//   1  the program exited with a nonzero code (fail)
//   2  the cycle limit was reached (timeout)
//   3  harness error: bad ELF or options, memory protocol violation, bus
//      error, unsupported HTIF command, RVFI stream error
//   4  co-simulation mismatch
//   5  an assertion failed in the simulation (tb/sva, $error or $fatal); the
//      simulator prints its message on stdout
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <memory>
#include <string>
#include <vector>

#include "Vtb_top.h"
#include "cosim.h"
#include "elf_loader.h"
#include "htif.h"
#include "mem_port.h"
#include "memory.h"
#include "rvfi.h"
#include "signals.h"
#include "spike_model.h"
#include "verilated.h"
#if VM_COVERAGE
#include "verilated_cov.h"
#endif

#ifndef HARNESS_NRET
#error "HARNESS_NRET must match the NRET parameter of the build"
#endif
#ifndef HARNESS_FETCH_WIDTH
#error "HARNESS_FETCH_WIDTH must match the FETCH_WIDTH parameter of the build"
#endif
#ifndef HARNESS_RVFI
#error "HARNESS_RVFI must match the RVFI_EN parameter of the build"
#endif
#ifndef HARNESS_RAM_BYTES
#error "HARNESS_RAM_BYTES must match the RAM_BYTES parameter of the build"
#endif

namespace {

constexpr uint32_t RAM_BASE = 0x80000000u;
constexpr uint32_t BUILD_RAM_BYTES = HARNESS_RAM_BYTES;
// A core with a PMA table has its RAM size fixed when it is built (spec 11.5).
#ifdef HARNESS_FIXED_RAM
constexpr bool FIXED_RAM = true;
#else
constexpr bool FIXED_RAM = false;
#endif
// Without an RVFI port there are no packets to compare or to trace (spec 11.5).
constexpr bool HAS_RVFI = HARNESS_RVFI != 0;
// Set by Verilator for a build with coverage (tb/cov).
constexpr bool HAS_COVERAGE = VM_COVERAGE != 0;
constexpr uint32_t RESET_PC = 0x80000000u;
constexpr unsigned RESET_CYCLES = 4;
// Longest wait for the packet of the exit store after its write (spec 6).
constexpr uint64_t EXIT_PACKET_CYCLES = 1000;

enum Status { PASS = 0, FAIL = 1, TIMEOUT = 2, ERROR = 3, MISMATCH = 4, ASSERTION = 5 };

struct Options {
    std::string elf;
    std::string trace;
    std::string coverage;
    uint64_t max_cycles = 1000000;
    uint64_t seed = 1;
    uint32_t ram_bytes = BUILD_RAM_BYTES;
    bool load_only = false;
    double imem_ready = 0.7, dmem_ready = 0.7;
    unsigned imem_lat_min = 1, imem_lat_max = 4;
    unsigned dmem_lat_min = 1, dmem_lat_max = 4;
    bool cosim = true;
    CosimOptions cosim_opt;
    std::string drive_irq;
};

void usage() {
    std::cerr << "usage: Vtb [options] <program.elf> [+plusargs]\n"
                 "  (RAM size of this build: "
              << BUILD_RAM_BYTES << " bytes" << (FIXED_RAM ? ", fixed" : "")
              << ")\n"
                 "  --trace FILE          write every RVFI packet to FILE\n"
                 "  --coverage FILE       write the coverage counts to FILE; needs a coverage build\n"
                 "  --max-cycles N        cycle limit (default 1000000)\n"
                 "  --seed N              seed for the memory models (default 1)\n"
                 "  --ram-bytes N         RAM size (default: that of the build)\n"
                 "  --imem-ready P        probability that imem ready is high (default 0.7)\n"
                 "  --dmem-ready P        same for dmem (default 0.7)\n"
                 "  --imem-lat MIN:MAX    imem response latency in cycles (default 1:4)\n"
                 "  --dmem-lat MIN:MAX    same for dmem (default 1:4)\n"
                 "  --load-only           load the ELF, print its layout and exit\n"
                 "  --no-cosim            do not run Spike in lockstep\n"
                 "  --num-hpm N           implemented custom counters, for rule S2 (default 6)\n"
                 "  --no-sync RULE        disable sync rule RULE (S1, S2, S3, S4 or S6); for tests only\n"
                 "  --drive-irq LINE      hold interrupt input LINE (m-soft, m-timer, m-ext or s-ext) at 1\n"
                 "                        after reset; for tests only\n";
}

[[noreturn]] void bad_option(const std::string &msg) {
    std::cerr << "harness: ERROR " << msg << "\n";
    usage();
    std::exit(ERROR);
}

uint64_t parse_u64(const std::string &opt, const char *s) {
    char *end = nullptr;
    errno = 0;
    const unsigned long long v = std::strtoull(s, &end, 0);
    if (errno != 0 || end == s || *end != '\0' || s[0] == '-') {
        bad_option("bad value for " + opt + ": " + s);
    }
    return v;
}

double parse_prob(const std::string &opt, const char *s) {
    char *end = nullptr;
    const double v = std::strtod(s, &end);
    if (end == s || *end != '\0' || !(v > 0.0 && v <= 1.0)) {
        bad_option("bad value for " + opt + " (need 0 < P <= 1): " + s);
    }
    return v;
}

void parse_lat(const std::string &opt, const char *s, unsigned &lo, unsigned &hi) {
    const char *colon = std::strchr(s, ':');
    if (colon == nullptr) {
        bad_option("bad value for " + opt + " (need MIN:MAX): " + s);
    }
    lo = static_cast<unsigned>(parse_u64(opt, std::string(s, colon).c_str()));
    hi = static_cast<unsigned>(parse_u64(opt, colon + 1));
    if (lo < 1 || hi < lo) {
        bad_option("bad value for " + opt + " (need 1 <= MIN <= MAX): " + s);
    }
}

Options parse_args(int argc, char **argv) {
    Options o;
    for (int i = 1; i < argc; i++) {
        const std::string a = argv[i];
        auto value = [&]() -> const char * {
            if (i + 1 >= argc) {
                bad_option(a + " needs a value");
            }
            return argv[++i];
        };
        if (a == "--trace") {
            o.trace = value();
        } else if (a == "--coverage") {
            o.coverage = value();
        } else if (a == "--max-cycles") {
            o.max_cycles = parse_u64(a, value());
        } else if (a == "--seed") {
            o.seed = parse_u64(a, value());
        } else if (a == "--ram-bytes") {
            const uint64_t n = parse_u64(a, value());
            if (n == 0 || n > 0x80000000ull || n % 64 != 0) {
                bad_option("--ram-bytes must be a nonzero multiple of 64, at most 2 GiB");
            }
            o.ram_bytes = static_cast<uint32_t>(n);
        } else if (a == "--imem-ready") {
            o.imem_ready = parse_prob(a, value());
        } else if (a == "--dmem-ready") {
            o.dmem_ready = parse_prob(a, value());
        } else if (a == "--imem-lat") {
            parse_lat(a, value(), o.imem_lat_min, o.imem_lat_max);
        } else if (a == "--dmem-lat") {
            parse_lat(a, value(), o.dmem_lat_min, o.dmem_lat_max);
        } else if (a == "--load-only") {
            o.load_only = true;
        } else if (a == "--no-cosim") {
            o.cosim = false;
        } else if (a == "--num-hpm") {
            const uint64_t n = parse_u64(a, value());
            if (n > 29) {
                bad_option("--num-hpm must be at most 29");
            }
            o.cosim_opt.num_hpm = static_cast<unsigned>(n);
        } else if (a == "--no-sync") {
            const std::string r = value();
            bool known = false;
            for (const std::string &k : Cosim::rules()) {
                known = known || k == r;
            }
            if (!known) {
                bad_option("unknown sync rule " + r);
            }
            o.cosim_opt.disabled_rules.insert(r);
        } else if (a == "--drive-irq") {
            o.drive_irq = value();
            if (o.drive_irq != "m-soft" && o.drive_irq != "m-timer" && o.drive_irq != "m-ext" &&
                o.drive_irq != "s-ext") {
                bad_option("unknown interrupt input " + o.drive_irq);
            }
        } else if (a == "--help" || a == "-h") {
            usage();
            std::exit(PASS);
        } else if (!a.empty() && a[0] == '+') {
            // Plusarg for the simulation; read by Verilated::commandArgs.
        } else if (!a.empty() && a[0] == '-') {
            bad_option("unknown option " + a);
        } else if (o.elf.empty()) {
            o.elf = a;
        } else {
            bad_option("more than one program given");
        }
    }
    if (o.elf.empty()) {
        bad_option("no program given");
    }
    if (FIXED_RAM && o.ram_bytes != BUILD_RAM_BYTES) {
        bad_option("--ram-bytes " + std::to_string(o.ram_bytes) + " differs from the core's RAM size, " +
                   std::to_string(BUILD_RAM_BYTES) + "; build the harness with RAM_BYTES=" +
                   std::to_string(o.ram_bytes));
    }
    if (!HAS_RVFI && (o.cosim || !o.trace.empty())) {
        bad_option("this build has no RVFI port (RVFI_EN = 0); run it with --no-cosim and without --trace");
    }
    if (!HAS_COVERAGE && !o.coverage.empty()) {
        bad_option("--coverage needs a build with coverage (make -C tb/harness coverage)");
    }
    if (o.cosim && o.ram_bytes % 4096 != 0) {
        bad_option("--ram-bytes must be a multiple of 4096 with co-simulation (Spike's page size)");
    }
    return o;
}

std::string hex8(uint32_t v) {
    char b[9];
    std::snprintf(b, sizeof b, "%08x", v);
    return b;
}

std::vector<RvfiPacket> collect_rvfi(const Vtb_top &t, unsigned &valid_bits) {
    std::vector<RvfiPacket> out;
    valid_bits = static_cast<unsigned>(sig_bits(t.rvfi_valid, 0, HARNESS_NRET));
    for (unsigned c = 0; c < HARNESS_NRET; c++) {
        if (!(valid_bits & (1u << c))) {
            continue;
        }
        RvfiPacket p;
        p.channel = c;
        p.order = sig_bits(t.rvfi_order, 64 * c, 64);
        p.insn = static_cast<uint32_t>(sig_bits(t.rvfi_insn, 32 * c, 32));
        p.trap = sig_bits(t.rvfi_trap, c, 1) != 0;
        p.halt = sig_bits(t.rvfi_halt, c, 1) != 0;
        p.intr = sig_bits(t.rvfi_intr, c, 1) != 0;
        p.mode = static_cast<unsigned>(sig_bits(t.rvfi_mode, 2 * c, 2));
        p.ixl = static_cast<unsigned>(sig_bits(t.rvfi_ixl, 2 * c, 2));
        p.rs1_addr = static_cast<unsigned>(sig_bits(t.rvfi_rs1_addr, 5 * c, 5));
        p.rs2_addr = static_cast<unsigned>(sig_bits(t.rvfi_rs2_addr, 5 * c, 5));
        p.rs1_rdata = static_cast<uint32_t>(sig_bits(t.rvfi_rs1_rdata, 32 * c, 32));
        p.rs2_rdata = static_cast<uint32_t>(sig_bits(t.rvfi_rs2_rdata, 32 * c, 32));
        p.rd_addr = static_cast<unsigned>(sig_bits(t.rvfi_rd_addr, 5 * c, 5));
        p.rd_wdata = static_cast<uint32_t>(sig_bits(t.rvfi_rd_wdata, 32 * c, 32));
        p.pc_rdata = static_cast<uint32_t>(sig_bits(t.rvfi_pc_rdata, 32 * c, 32));
        p.pc_wdata = static_cast<uint32_t>(sig_bits(t.rvfi_pc_wdata, 32 * c, 32));
        p.mem_addr = static_cast<uint32_t>(sig_bits(t.rvfi_mem_addr, 32 * c, 32));
        p.mem_rmask = static_cast<unsigned>(sig_bits(t.rvfi_mem_rmask, 4 * c, 4));
        p.mem_wmask = static_cast<unsigned>(sig_bits(t.rvfi_mem_wmask, 4 * c, 4));
        p.mem_rdata = static_cast<uint32_t>(sig_bits(t.rvfi_mem_rdata, 32 * c, 32));
        p.mem_wdata = static_cast<uint32_t>(sig_bits(t.rvfi_mem_wdata, 32 * c, 32));
        unsigned k = 0;
#define RVFI_GET_CSR(name, w)                                                    \
    p.csr[k].rmask = sig_bits(t.rvfi_csr_##name##_rmask, (w) * c, (w));          \
    p.csr[k].wmask = sig_bits(t.rvfi_csr_##name##_wmask, (w) * c, (w));          \
    p.csr[k].rdata = sig_bits(t.rvfi_csr_##name##_rdata, (w) * c, (w));          \
    p.csr[k].wdata = sig_bits(t.rvfi_csr_##name##_wdata, (w) * c, (w));          \
    k++;
        RVFI_CSR_LIST(RVFI_GET_CSR)
#undef RVFI_GET_CSR
        out.push_back(p);
    }
    return out;
}

void print_port_stats(const char *name, const MemPort &port) {
    const MemPortStats &s = port.stats();
    std::cerr << "harness: " << name << " requests " << s.requests << ", stall cycles " << s.stall_cycles
              << ", cycles by requests in flight:";
    for (size_t n = 0; n < s.occupancy.size(); n++) {
        if (s.occupancy[n] != 0) {
            std::cerr << " " << n << "=" << s.occupancy[n];
        }
    }
    std::cerr << "\n";
}

int run(const Options &opt, int argc, char **argv) {
    Memory ram(RAM_BASE, opt.ram_bytes);
    ElfImage img;
    try {
        img = load_elf(opt.elf, ram, RESET_PC);
    } catch (const ElfError &e) {
        std::cerr << "harness: ERROR cannot load " << opt.elf << ": " << e.what() << "\n";
        return ERROR;
    }
    if (opt.load_only) {
        std::cout << "entry " << hex8(img.entry) << "\n"
                  << "tohost " << hex8(img.tohost) << "\n"
                  << "fromhost " << hex8(img.fromhost) << "\n";
        for (const ElfSegment &s : img.segments) {
            std::cout << "segment " << hex8(s.addr) << " filesz " << hex8(s.filesz) << " memsz " << hex8(s.memsz)
                      << "\n";
        }
        return PASS;
    }

    // Spike gets its own RAM, loaded from the same ELF (spec 11.1).
    std::unique_ptr<SpikeModel> spike;
    std::unique_ptr<Cosim> cosim;
    if (opt.cosim) {
        auto spike_ram = std::make_unique<Memory>(RAM_BASE, opt.ram_bytes);
        try {
            load_elf(opt.elf, *spike_ram, RESET_PC);
            spike = std::make_unique<SpikeModel>(std::move(spike_ram), RESET_PC);
            // Rule S4 needs the synced ranges; without them (--no-sync S4,
            // for tests) the HTIF words are plain RAM to Spike.
            if (opt.cosim_opt.disabled_rules.count("S4") == 0) {
                spike->add_synced(img.tohost, 8);
                spike->add_synced(img.fromhost, 8);
            }
        } catch (const std::exception &e) {
            std::cerr << "harness: ERROR cannot set up Spike: " << e.what() << "\n";
            return ERROR;
        }
        cosim = std::make_unique<Cosim>(*spike, opt.cosim_opt, std::cerr);
    }

    std::ofstream trace;
    if (!opt.trace.empty()) {
        trace.open(opt.trace);
        if (!trace) {
            std::cerr << "harness: ERROR cannot write trace file " << opt.trace << "\n";
            return ERROR;
        }
    }

    MemPortConfig icfg;
    icfg.name = "imem";
    icfg.data_words = HARNESS_FETCH_WIDTH;
    icfg.writable = false;
    icfg.ready_prob = opt.imem_ready;
    icfg.lat_min = opt.imem_lat_min;
    icfg.lat_max = opt.imem_lat_max;
    MemPortConfig dcfg;
    dcfg.name = "dmem";
    dcfg.ready_prob = opt.dmem_ready;
    dcfg.lat_min = opt.dmem_lat_min;
    dcfg.lat_max = opt.dmem_lat_max;
    // Separate, reproducible random streams for the two ports.
    MemPort imem(icfg, ram, opt.seed * 2 + 1);
    MemPort dmem(dcfg, ram, opt.seed * 2 + 2);
    Htif htif(ram, img.tohost, img.fromhost, std::cout);
    RvfiStream stream;

    auto ctx = std::make_unique<VerilatedContext>();
    // Without this, a failed assertion would end the process with status 1,
    // the status of a failing program.
    ctx->fatalOnError(false);
    ctx->commandArgs(argc, argv);
    auto top = std::make_unique<Vtb_top>(ctx.get());

    top->clk = 0;
    top->rst = 1;
    top->imem_req_ready = 0;
    top->imem_rsp_valid = 0;
    top->imem_rsp_err = 0;
    top->dmem_req_ready = 0;
    top->dmem_rsp_valid = 0;
    top->dmem_rsp_err = 0;
    top->irq_m_soft = 0;
    top->irq_m_timer = 0;
    top->irq_m_ext = 0;
    top->irq_s_ext = 0;
    top->eval();
    for (unsigned i = 0; i < RESET_CYCLES; i++) {
        top->clk = 1;
        top->eval();
        top->clk = 0;
        top->eval();
    }
    top->rst = 0;
    top->irq_m_soft = opt.drive_irq == "m-soft";
    top->irq_m_timer = opt.drive_irq == "m-timer";
    top->irq_m_ext = opt.drive_irq == "m-ext";
    top->irq_s_ext = opt.drive_irq == "s-ext";

    auto stop_with = [&](Status status, const std::string &msg) {
        std::cerr << "harness: " << msg << "\n";
        const std::vector<std::string> last = stream.history();
        if (!last.empty()) {
            std::cerr << "harness: last " << last.size() << " retired packets:\n";
            for (const std::string &l : last) {
                std::cerr << "harness:   " << l << "\n";
            }
        }
        top->final();
        return status;
    };
    auto report_error = [&](const std::string &msg) { return stop_with(ERROR, "ERROR " + msg); };

    if (ctx->gotError()) {
        return stop_with(ASSERTION, "ASSERTION failed during reset");
    }

    // Ends the cycle. Also called after a memory protocol or RVFI stream error,
    // so that an assertion that fails at this edge prints its message too (spec
    // 11.5). No other exception is expected in the loop; one would end the
    // process instead of being reported as an error of the core's signals.
    auto clock_edge = [&] {
        top->clk = 1;
        top->eval();
    };

    // Stores to the low word of tohost: performed on the data port up to the
    // exit store, and checked on RVFI. They come in the same order, so the
    // exit store's packet has been checked when the counts are equal.
    uint64_t tohost_writes = 0, tohost_packets = 0;
    uint64_t exit_cycle = 0;

    uint64_t cycle = 0;
    for (; cycle < opt.max_cycles || htif.state() == Htif::State::Exited; cycle++) {
        imem.begin_cycle(cycle);
        dmem.begin_cycle(cycle);
        top->imem_req_ready = imem.ready();
        top->imem_rsp_valid = imem.response().valid;
        for (unsigned w = 0; w < HARNESS_FETCH_WIDTH; w++) {
            sig_set_word(top->imem_rsp_data, w, imem.response().data[w]);
        }
        top->dmem_req_ready = dmem.ready();
        top->dmem_rsp_valid = dmem.response().valid;
        top->dmem_rsp_rdata = dmem.response().data[0];
        top->clk = 0;
        top->eval();

        try {
            MemRequest ireq;
            ireq.valid = top->imem_req_valid;
            ireq.addr = top->imem_req_addr;
            imem.end_cycle(ireq);

            MemRequest dreq;
            dreq.valid = top->dmem_req_valid;
            dreq.addr = top->dmem_req_addr;
            dreq.we = top->dmem_req_we;
            dreq.size = top->dmem_req_size;
            dreq.wdata = top->dmem_req_wdata;
            dreq.wstrb = top->dmem_req_wstrb;
            const auto acc = dmem.end_cycle(dreq);
            if (acc && acc->req.we && htif.state() == Htif::State::Running) {
                if (htif.is_command_write(acc->req.addr, acc->req.wstrb)) {
                    tohost_writes++;
                }
                htif.on_write(acc->req.addr, acc->req.wstrb);
                exit_cycle = cycle;
            }

            unsigned valid_bits = 0;
            const std::vector<RvfiPacket> packets = collect_rvfi(*top, valid_bits);
            stream.cycle(cycle, valid_bits, HARNESS_NRET, packets);
            if (trace.is_open()) {
                for (const RvfiPacket &p : packets) {
                    trace << format_packet(p) << "\n";
                }
            }
            for (const RvfiPacket &p : packets) {
                if (cosim && !cosim->check(p)) {
                    for (const std::string &l : cosim->report()) {
                        std::cerr << "harness: " << l << "\n";
                    }
                    top->final();
                    return MISMATCH;
                }
                if (htif.is_command_write(p.mem_addr, p.mem_wmask)) {
                    tohost_packets++;
                }
            }
        } catch (const MemPortError &e) {
            clock_edge();
            return report_error(e.what());
        } catch (const RvfiStreamError &e) {
            clock_edge();
            return report_error(std::string("RVFI: ") + e.what());
        }

        clock_edge();

        if (ctx->gotError()) {
            return stop_with(ASSERTION, "ASSERTION failed in cycle " + std::to_string(cycle));
        }
        if (htif.state() == Htif::State::Error) {
            return report_error(std::string("HTIF: ") + htif.error());
        }
        if (htif.state() == Htif::State::Exited) {
            if (!HAS_RVFI || tohost_packets >= tohost_writes) {
                cycle++;
                break;
            }
            if (cycle - exit_cycle >= EXIT_PACKET_CYCLES) {
                return report_error("no RVFI packet for the exit store within " + std::to_string(EXIT_PACKET_CYCLES) +
                                    " cycles after its write");
            }
        }
    }
    top->final();
#if VM_COVERAGE
    if (!opt.coverage.empty()) {
        ctx->coveragep()->write(opt.coverage);
    }
#endif

    print_port_stats("imem", imem);
    print_port_stats("dmem", dmem);
    if (cosim) {
        std::cerr << "harness: cosim compared " << cosim->compared() << " packets; sync overrides:";
        for (const auto &[rule, n] : cosim->sync_counts()) {
            std::cerr << " " << rule << "=" << n;
        }
        std::cerr << "\nharness: cosim compared " << cosim->compared() - cosim->traps() << " retired instructions and "
                  << cosim->traps() << " trap packets\n";
    } else {
        std::cerr << "harness: cosim off\n";
    }
    const std::string where = " after " + std::to_string(cycle) + " cycles, " + std::to_string(stream.retired()) +
                              " instructions retired";
    if (htif.state() == Htif::State::Exited) {
        if (htif.exit_code() == 0) {
            std::cerr << "harness: PASS exit code 0" << where << "\n";
            return PASS;
        }
        std::cerr << "harness: FAIL exit code " << htif.exit_code() << where << "\n";
        return FAIL;
    }
    std::cerr << "harness: TIMEOUT cycle limit " << opt.max_cycles << " reached" << where << "\n";
    return TIMEOUT;
}

}  // namespace

int main(int argc, char **argv) {
    const Options opt = parse_args(argc, argv);
    return run(opt, argc, argv);
}

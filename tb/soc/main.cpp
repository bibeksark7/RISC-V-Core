// Testbench of the system on chip (verification plan SOC-2, spec sections 2.1 to 2.7).
//
//   Vsoc [options] <program.elf> [+plusargs for the simulation]
//
// The RAM of the system loads the .hex file next to the ELF file, as the FPGA build does. Spike gets
// its memory from the ELF file and runs in lockstep, with the comparison of the harness
// (tb/harness/cosim.h). A load from the I/O region returns the core's data to Spike (rule S4).
//
// Checked in every cycle, besides the assertions:
//   - A receiver decodes the serial output. Each byte must be the one that the program wrote to THR,
//     in the same order, and at the end none may be missing.
//   - The digits and the LEDs show what the program wrote to the output register.
//   - In lockstep: each store to the I/O region that Spike agrees with is the request that the units
//     got, in the same order.
//
// A run ends when the program turns on LEDR0 or LEDR1 and its last byte has left. The decoded text goes
// to standard output, everything else to standard error.
//
// Options:
//   --max-cycles N    limit for each run (default 1000000)
//   --no-cosim        without Spike; required for the build without the RVFI port
//   --runs N          press the reset button after each run and run again, N runs in all. Every
//                     run must take the same cycles and give the same output (default 1)
//   --reset-at N      before the first run, start the program and press the button after N cycles
//
// Exit status, as in the harness: 0 pass, 1 the program failed, 2 cycle limit, 3 error of an output or of
// an option, 4 mismatch with Spike, 5 assertion.
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <filesystem>
#include <iostream>
#include <memory>
#include <streambuf>
#include <string>
#include <unistd.h>
#include <vector>

#include "Vsoc_tb.h"
#include "cosim.h"
#include "elf_loader.h"
#include "memory.h"
#include "rvfi.h"
#include "rvfi_signals.h"
#include "spike_model.h"
#include "uart_receiver.h"
#include "verilated.h"

#ifndef SOC_RVFI
#error "SOC_RVFI must match the RVFI_EN parameter of the build"
#endif

namespace {

constexpr uint32_t RAM_BASE = 0x80000000u, RAM_BYTES = 131072;
constexpr uint32_t IO_BASE = 0x10000000u, IO_BYTES = 0x2000;
constexpr uint32_t UART = 0x10000000u, OUTPUT = 0x10001000u;
constexpr uint32_t UART_DIVISOR = 22;  // after reset
constexpr unsigned RESET_CYCLES = 20;
constexpr uint32_t LED_PASS = 1, LED_FAIL = 2;

enum Status { PASS = 0, FAIL = 1, TIMEOUT = 2, ERROR = 3, MISMATCH = 4, ASSERTION = 5 };

struct Options {
    std::string elf;
    uint64_t max_cycles = 1000000;
    uint64_t reset_at = 0;
    unsigned runs = 1;
    bool cosim = true;
};

[[noreturn]] void bad_option(const std::string &message) {
    std::cerr << "soc: ERROR " << message << "\n";
    std::exit(ERROR);
}

Options parse_args(int argc, char **argv) {
    Options o;
    for (int i = 1; i < argc; i++) {
        const std::string a = argv[i];
        auto number = [&]() -> uint64_t {
            char *end = nullptr;
            const char *text = i + 1 < argc ? argv[++i] : "";
            const uint64_t n = std::strtoull(text, &end, 0);
            if (*text < '0' || *text > '9' || *end != '\0' || n == 0) {
                bad_option(a + " needs a number above 0");
            }
            return n;
        };
        if (a == "--max-cycles") {
            o.max_cycles = number();
        } else if (a == "--runs") {
            o.runs = static_cast<unsigned>(number());
        } else if (a == "--reset-at") {
            o.reset_at = number();
        } else if (a == "--no-cosim") {
            o.cosim = false;
        } else if (a[0] == '+') {
            // For the simulation, read by Verilated::commandArgs.
        } else if (a[0] == '-' || !o.elf.empty()) {
            bad_option("unknown option or a second program: " + a);
        } else {
            o.elf = a;
        }
    }
    if (o.elf.empty()) {
        bad_option("no program given");
    }
    if (o.cosim && !SOC_RVFI) {
        bad_option("this build has no RVFI port; run it with --no-cosim");
    }
    return o;
}

// A program that waits for the UART reads the same register again and again, and each read is one
// line of the sync log. This passes only the first of several lines that differ in their packet number.
class SyncLog : public std::streambuf {
  public:
    explicit SyncLog(std::ostream &out) : out_(out) {}
    uint64_t left_out() const { return left_out_; }

  protected:
    int overflow(int c) override {
        if (c != '\n') {
            line_ += static_cast<char>(c);
            return c;
        }
        // "harness: SYNC <order> <the rest>"
        const size_t rest = line_.find(' ', std::string("harness: SYNC ").size());
        const std::string text = rest == std::string::npos ? line_ : line_.substr(rest);
        if (text == last_) {
            left_out_++;
        } else {
            out_ << line_ << "\n";
        }
        last_ = text;
        line_.clear();
        return c;
    }

  private:
    std::ostream &out_;
    std::string line_, last_;
    uint64_t left_out_ = 0;
};

// A store to the I/O region: the first byte's address, and only the bytes that are written.
struct IoStore {
    uint32_t addr = 0;
    unsigned mask = 0;
    uint32_t data = 0;
    bool operator==(const IoStore &o) const { return addr == o.addr && mask == o.mask && data == o.data; }
};

IoStore io_store(uint32_t addr, unsigned mask, uint32_t data) {
    IoStore s{addr, mask, 0};
    for (unsigned b = 0; b < 4; b++) {
        if ((mask >> b) & 1) {
            s.data |= data & (0xFFu << (8 * b));
        }
    }
    return s;
}

std::string describe(const IoStore &s) {
    char text[64];
    std::snprintf(text, sizeof text, "address %08x, bytes %x, data %08x", s.addr, s.mask, s.data);
    return text;
}

// What the program has written to the I/O registers, from the requests on the data port.
class IoModel {
  public:
    void store(uint32_t word_addr, unsigned strobe, uint32_t data) {
        const bool dlab = (lcr_ & 0x80) != 0;
        for (unsigned b = 0; b < 4; b++) {
            if (!((strobe >> b) & 1)) {
                continue;
            }
            const uint32_t value = (data >> (8 * b)) & 0xFF, addr = word_addr + b;
            if (addr >= OUTPUT && addr < OUTPUT + 4) {
                output_ = (output_ & ~(0xFFu << (8 * b))) | (value << (8 * b));
            } else if (addr == UART && !dlab) {
                bytes.push_back(static_cast<uint8_t>(value));
            } else if (addr == UART || (addr == UART + 1 && dlab)) {
                divisor_ = (divisor_ & ~(0xFFu << (8 * b))) | (value << (8 * b));
            } else if (addr == UART + 3) {
                lcr_ = value;
            }
        }
    }
    uint32_t output() const { return output_; }
    uint32_t bit_cycles() const { return 16 * (divisor_ == 0 ? 1 : divisor_); }

    std::deque<uint8_t> bytes;  // written to THR and not yet received

  private:
    uint32_t lcr_ = 3, divisor_ = UART_DIVISOR, output_ = 0;
};

struct Run {
    Status status = ERROR;
    std::string text;
    uint32_t output = 0;
    uint64_t cycles = 0, retired = 0;
};

class Bench {
  public:
    Bench(const Options &opt, int argc, char **argv) : opt_(opt), sync_log_(std::cerr), sync_out_(&sync_log_) {
        auto ram = std::make_unique<Memory>(RAM_BASE, RAM_BYTES);
        load_elf(opt.elf, *ram, RAM_BASE, false);
        spike_ram_ = std::move(ram);

        ctx_ = std::make_unique<VerilatedContext>();
        ctx_->fatalOnError(false);
        ctx_->commandArgs(argc, argv);
        top_ = std::make_unique<Vsoc_tb>(ctx_.get());
        // The name of the file is fixed when the simulation is built, so it gets a folder of its own.
        namespace fs = std::filesystem;
        const fs::path hex = fs::absolute(fs::path(opt.elf).replace_extension(".hex")), here = fs::current_path();
        if (!fs::exists(hex)) {
            throw std::runtime_error("no file " + hex.string());
        }
        std::string folder = (fs::temp_directory_path() / "soc-XXXXXX").string();
        if (mkdtemp(folder.data()) == nullptr) {
            throw std::runtime_error("cannot make a temporary folder");
        }
        fs::create_symlink(hex, fs::path(folder) / "program.hex");
        fs::current_path(folder);
        top_->clk = 0;
        top_->rst = 1;
        top_->eval();
        fs::current_path(here);
        fs::remove_all(folder);
    }
    ~Bench() { top_->final(); }

    // Reset, then the program until it ends, or for `stop_at` cycles if that is not 0.
    Run run(uint64_t stop_at);

    uint64_t compared = 0, traps = 0, syncs = 0;
    uint64_t sync_lines_left_out() const { return sync_log_.left_out(); }

  private:
    void clock_edge() {
        top_->clk = 1;
        top_->eval();
        top_->clk = 0;
        top_->eval();
    }

    Options opt_;
    SyncLog sync_log_;
    std::ostream sync_out_;
    std::unique_ptr<Memory> spike_ram_;  // Spike's RAM at the start of the next run
    std::unique_ptr<VerilatedContext> ctx_;
    std::unique_ptr<Vsoc_tb> top_;
};

Run Bench::run(uint64_t stop_at) {
    Run r;
    top_->rst = 1;
    for (unsigned i = 0; i < RESET_CYCLES; i++) {
        clock_edge();
    }
    top_->rst = 0;
    top_->eval();

    // The RAM keeps its contents, and so does Spike's.
    std::unique_ptr<SpikeModel> spike;
    std::unique_ptr<Cosim> cosim;
    if (opt_.cosim) {
        spike = std::make_unique<SpikeModel>(std::make_unique<Memory>(*spike_ram_), RAM_BASE);
        spike->add_io(IO_BASE, IO_BYTES);
        cosim = std::make_unique<Cosim>(*spike, CosimOptions{}, sync_out_);
    }
    IoModel io;
    UartReceiver receiver;
    RvfiStream stream;
    std::deque<IoStore> unconfirmed;  // requests of stores whose packet has not come yet

    auto stop_with = [&](Status status, const std::string &message) {
        std::cerr << "soc: " << message << "\n";
        for (const std::string &line : stream.history()) {
            std::cerr << "soc:   " << line << "\n";
        }
        r.status = status;
        return r;
    };

    // A byte uses the divisor from the cycle before its start bit, in which the UART took it from THR.
    uint32_t bit_cycles = io.bit_cycles();
    bool ended = false;
    uint64_t end_cycle = 0;
    uint64_t cycle = 0;
    for (;; cycle++) {
        if (stop_at != 0 && cycle == stop_at) {
            r.status = PASS;
            break;
        }
        const uint32_t pins = static_cast<uint32_t>(top_->leds) << 24 | top_->digits;
        if (pins != io.output()) {
            char text[80];
            std::snprintf(text, sizeof text, "ERROR the digits and LEDs show %08x, written was %08x", pins, io.output());
            return stop_with(ERROR, text);
        }
        try {
            const auto byte = receiver.cycle(top_->uart_tx, bit_cycles);
            bit_cycles = io.bit_cycles();
            if (byte) {
                if (io.bytes.empty() || io.bytes.front() != *byte) {
                    return stop_with(ERROR, "ERROR UART: received byte " + std::to_string(r.text.size()) + " is " +
                                                std::to_string(*byte) + ", written was " +
                                                (io.bytes.empty() ? "nothing" : std::to_string(io.bytes.front())));
                }
                io.bytes.pop_front();
                r.text += static_cast<char>(*byte);
            }
            if (SOC_RVFI) {
                unsigned valid_bits = 0;
                const std::vector<RvfiPacket> packets = collect_rvfi<1>(*top_, valid_bits);
                stream.cycle(cycle, valid_bits, 1, packets);
                for (const RvfiPacket &p : packets) {
                    if (cosim && !cosim->check(p)) {
                        for (const std::string &line : cosim->report()) {
                            std::cerr << "soc: " << line << "\n";
                        }
                        r.status = MISMATCH;
                        return r;
                    }
                    if (p.mem_wmask != 0 && p.mem_addr - IO_BASE < IO_BYTES) {
                        const IoStore s = io_store(p.mem_addr, p.mem_wmask, p.mem_wdata);
                        if (unconfirmed.empty() || !(unconfirmed.front() == s)) {
                            return stop_with(ERROR, "ERROR store: " + describe(s) + "; request: " +
                                                        (unconfirmed.empty() ? "none" : describe(unconfirmed.front())));
                        }
                        unconfirmed.pop_front();
                    }
                }
            }
        } catch (const std::runtime_error &e) {
            return stop_with(ERROR, std::string("ERROR ") + e.what());
        }
        if (top_->dmem_req_valid && top_->dmem_req_we && top_->dmem_req_addr - IO_BASE < IO_BYTES) {
            const unsigned lane = top_->dmem_req_addr & 3;
            io.store(top_->dmem_req_addr & ~3u, top_->dmem_req_wstrb, top_->dmem_req_wdata);
            unconfirmed.push_back(io_store(top_->dmem_req_addr, top_->dmem_req_wstrb >> lane,
                                           top_->dmem_req_wdata >> (8 * lane)));
        }

        clock_edge();
        if (ctx_->gotError()) {
            return stop_with(ASSERTION, "ASSERTION failed in cycle " + std::to_string(cycle));
        }

        if (!ended && (pins >> 24 & (LED_PASS | LED_FAIL)) != 0) {
            ended = true;
            end_cycle = cycle;
            r.cycles = cycle;
            r.retired = stream.retired();
            r.output = pins;
        }
        // Two bytes can still be on their way, then the line must stay idle for as long as one takes.
        if (ended && cycle - end_cycle > 31ull * io.bit_cycles()) {
            break;
        }
        if (!ended && cycle >= opt_.max_cycles) {
            r.cycles = cycle;
            return stop_with(TIMEOUT, "TIMEOUT cycle limit " + std::to_string(opt_.max_cycles) + " reached");
        }
    }

    if (cosim) {
        compared += cosim->compared();
        traps += cosim->traps();
        for (const auto &[rule, n] : cosim->sync_counts()) {
            syncs += n;
        }
        spike_ram_ = std::make_unique<Memory>(spike->ram());
    }
    if (stop_at != 0) {
        return r;
    }
    if (!io.bytes.empty() || !receiver.idle()) {
        return stop_with(ERROR, "ERROR UART: " + std::to_string(io.bytes.size()) + " bytes did not leave");
    }
    if (SOC_RVFI && !unconfirmed.empty()) {
        return stop_with(ERROR, "ERROR a request of a store without a packet: " + describe(unconfirmed.front()));
    }
    const uint32_t leds = r.output >> 24;
    if (leds != LED_PASS && leds != LED_FAIL) {
        return stop_with(ERROR, "ERROR the LEDs at the end are " + std::to_string(leds));
    }
    r.status = leds == LED_PASS ? PASS : FAIL;
    return r;
}

int run(const Options &opt, int argc, char **argv) {
    Bench bench(opt, argc, argv);
    if (opt.reset_at != 0) {
        const Run cut = bench.run(opt.reset_at);
        if (cut.status != PASS) {
            return cut.status;
        }
        std::cerr << "soc: reset after " << opt.reset_at << " cycles and " << cut.text.size() << " bytes\n";
    }
    Run first;
    for (unsigned n = 0; n < opt.runs; n++) {
        const Run r = bench.run(0);
        if (n == 0) {
            first = r;
            std::cout << r.text << std::flush;
        }
        if (r.status != PASS && r.status != FAIL) {
            return r.status;
        }
        if (r.text != first.text || r.output != first.output || r.cycles != first.cycles) {
            std::cerr << "soc: ERROR run " << n + 1 << " differs from the first one: " << r.cycles << " cycles instead of "
                      << first.cycles << "\n";
            return ERROR;
        }
    }
    if (opt.cosim) {
        std::cerr << "soc: cosim compared " << bench.compared - bench.traps << " retired instructions and "
                  << bench.traps << " trap packets, " << bench.syncs << " sync overrides, "
                  << bench.sync_lines_left_out() << " of them equal to the one before and not shown\n";
    } else {
        std::cerr << "soc: cosim off\n";
    }
    char digits[8];
    std::snprintf(digits, sizeof digits, "%06x", first.output & 0xFFFFFF);
    std::cerr << "soc: " << (first.status == PASS ? "PASS" : "FAIL") << ", digits " << digits << ", " << opt.runs
              << (opt.runs == 1 ? " run of " : " equal runs of ") << first.cycles << " cycles, " << first.retired
              << " instructions retired, " << first.text.size() << " bytes received\n";
    return first.status;
}

}  // namespace

int main(int argc, char **argv) {
    const Options opt = parse_args(argc, argv);
    try {
        return run(opt, argc, argv);
    } catch (const std::exception &e) {
        std::cerr << "soc: ERROR " << e.what() << "\n";
        return ERROR;
    }
}

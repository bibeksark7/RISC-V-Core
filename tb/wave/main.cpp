// Runs one program on the in-order core and writes a waveform of it.
//
//   Vtb <program.elf> <waveform.fst>
//
// The memory answers every request in the next cycle, so the picture shows the
// pipeline and not the memory. Spike does not run: the programs of sw/directed check
// themselves, and the harness (tb/harness) runs them in lockstep. One clock cycle is
// 10 ns in the file. That is only the scale of the picture; it says nothing about the
// clock frequency that the core can reach.
//
// Prints the first forwarding event and the first load-use stall (wave_events.sv), each
// with the time window to show.
//
// Exit status: 0 the program passed and both events were found; 1 the program failed;
// 2 it did not end; 3 an event is missing; 4 a file or a memory request is wrong.
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <memory>

#include "Vtb_top.h"
#include "Vtb_top__Dpi.h"
#include "elf_loader.h"
#include "htif.h"
#include "mem_port.h"
#include "memory.h"
#include "verilated.h"
#include "verilated_fst_c.h"

namespace {

constexpr uint32_t RAM_BASE = 0x80000000u;
constexpr uint32_t RAM_BYTES = 0x01000000u;  // the default of tb_top
constexpr uint64_t MAX_CYCLES = 1000000;
constexpr uint64_t CYCLE_NS = 10;
constexpr uint64_t CYCLES_BEFORE = 4, CYCLES_AFTER = 5;

struct Event {
    bool found = false;
    uint64_t cycle = 0;
    unsigned reg = 0;
    uint32_t consumer = 0, producer = 0;
    uint32_t mem_value = 0, wb_value = 0, read_value = 0;
};

uint64_t now = 0;  // current cycle, counted from the end of the reset
Event forward, load_use;

void print_window(const char *name, const Event &e) {
    const uint64_t first = e.cycle < CYCLES_BEFORE ? 0 : e.cycle - CYCLES_BEFORE;
    std::printf("%s: show %llu ns to %llu ns, event at %llu ns\n", name,
                static_cast<unsigned long long>(first * CYCLE_NS),
                static_cast<unsigned long long>((e.cycle + CYCLES_AFTER) * CYCLE_NS),
                static_cast<unsigned long long>(e.cycle * CYCLE_NS));
}

int run(const char *elf, const char *file) {
    Memory ram(RAM_BASE, RAM_BYTES);
    const ElfImage img = load_elf(elf, ram, RAM_BASE);
    MemPortConfig icfg;
    icfg.name = "imem";
    icfg.writable = false;
    MemPortConfig dcfg;
    dcfg.name = "dmem";
    MemPort imem(icfg, ram, 1);
    MemPort dmem(dcfg, ram, 1);
    Htif htif(ram, img.tohost, img.fromhost, std::cout);

    auto ctx = std::make_unique<VerilatedContext>();
    ctx->traceEverOn(true);
    auto top = std::make_unique<Vtb_top>(ctx.get());
    VerilatedFstC fst;
    top->trace(&fst, 99);

    top->rst = 1;
    for (int i = 0; i < 4; i++) {
        top->clk = 1;
        top->eval();
        top->clk = 0;
        top->eval();
    }
    top->rst = 0;
    fst.open(file);
    if (!fst.isOpen()) {
        std::fprintf(stderr, "wave: cannot write %s\n", file);
        return 4;
    }

    // As on the harness, the run ends when the store that ends the program has retired.
    uint64_t exit_writes = 0, exit_packets = 0;
    for (; now < MAX_CYCLES; now++) {
        imem.begin_cycle(now);
        dmem.begin_cycle(now);
        top->imem_req_ready = imem.ready();
        top->imem_rsp_valid = imem.response().valid;
        top->imem_rsp_data = imem.response().data[0];
        top->dmem_req_ready = dmem.ready();
        top->dmem_rsp_valid = dmem.response().valid;
        top->dmem_rsp_rdata = dmem.response().data[0];
        top->clk = 0;
        top->eval();
        fst.dump(now * CYCLE_NS);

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
        const auto accepted = dmem.end_cycle(dreq);
        if (accepted && accepted->req.we && htif.state() == Htif::State::Running) {
            exit_writes += htif.is_command_write(accepted->req.addr, accepted->req.wstrb);
            htif.on_write(accepted->req.addr, accepted->req.wstrb);
        }
        exit_packets += top->rvfi_valid && htif.is_command_write(top->rvfi_mem_addr, top->rvfi_mem_wmask);

        top->clk = 1;
        top->eval();
        fst.dump(now * CYCLE_NS + CYCLE_NS / 2);
        if (htif.state() != Htif::State::Running && exit_packets >= exit_writes) {
            now++;
            break;
        }
    }
    top->final();
    fst.close();

    if (htif.state() == Htif::State::Error) {
        std::fprintf(stderr, "wave: %s\n", htif.error().c_str());
        return 4;
    }
    if (htif.state() != Htif::State::Exited) {
        std::fprintf(stderr, "wave: the program did not end within %llu cycles\n",
                     static_cast<unsigned long long>(MAX_CYCLES));
        return 2;
    }
    if (htif.exit_code() != 0) {
        std::fprintf(stderr, "wave: the program failed with exit code %u\n", htif.exit_code());
        return 1;
    }
    std::printf("%s: the program passed after %llu cycles\n", file, static_cast<unsigned long long>(now));
    if (forward.found) {
        print_window("forwarding from MEM to EX", forward);
        std::printf("  x%u of the instruction at %08x, in EX, comes from the instruction at %08x, in MEM\n"
                    "  register file %08x (oldest), WB %08x, MEM %08x (newest, used)\n",
                    forward.reg, forward.consumer, forward.producer, forward.read_value, forward.wb_value,
                    forward.mem_value);
    }
    if (load_use.found) {
        print_window("load-use stall", load_use);
        std::printf("  the instruction at %08x waits in ID for x%u of the load at %08x, in EX\n",
                    load_use.consumer, load_use.reg, load_use.producer);
    }
    std::fflush(stdout);
    if (!forward.found || !load_use.found) {
        std::fprintf(stderr, "wave: the program has no %s\n",
                     forward.found ? "load-use stall" : "forwarding event of the kind to show");
        return 3;
    }
    return 0;
}

}  // namespace

void wave_forward(unsigned reg, unsigned consumer, unsigned producer, unsigned mem_value, unsigned wb_value,
                  unsigned read_value) {
    if (!forward.found) forward = {true, now, reg, consumer, producer, mem_value, wb_value, read_value};
}

void wave_load_use(unsigned reg, unsigned consumer, unsigned producer) {
    if (!load_use.found) load_use = {true, now, reg, consumer, producer, 0, 0, 0};
}

int main(int argc, char **argv) {
    if (argc != 3) {
        std::fprintf(stderr, "usage: Vtb <program.elf> <waveform.fst>\n");
        return 4;
    }
    try {
        return run(argv[1], argv[2]);
    } catch (const std::exception &e) {
        std::fprintf(stderr, "wave: %s\n", e.what());
        return 4;
    }
}

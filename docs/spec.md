# Microarchitecture specification

This is the authoritative hardware specification for the project. Every change to it, or to a
module interface it defines, is recorded with its reason in [decisions.md](decisions.md). Sections marked **(preliminary)** describe later milestones; they
fix the constraints that earlier work must respect, and are completed in the phase that builds
them.

Contents
1. Scope and ISA
2. Platform: memory map, reset, physical memory attributes
3. Core interface
4. Control and status registers
5. Performance counters
6. Host-target interface (HTIF)
7. Milestone 1: in-order pipeline
8. Milestone 2: out-of-order core
9. Milestones 3 and 4 (preliminary)
10. RVFI retirement port
11. Co-simulation contract
12. Formal verification configuration
13. Open items

---

## 1. Scope and ISA

| Milestone | Core | ISA | Privilege |
|---|---|---|---|
| M1 | 5-stage in-order | RV32I, M, Zicsr, Zifencei | M only |
| M2 | out-of-order, 2-wide | same as M1 | M only |
| M3 | M2 plus branch prediction, L1 caches, AXI4 | same as M1 | M only |
| M4 | M3 plus privileged system | adds A | M, S, U; Sv32 |

Not implemented in M1 to M3 (all raise illegal instruction): C, F, D, A, Zicntr (`cycle`,
`time`, `instret`), Zihpm user counters, PMP, S and U modes. `XLEN` = 32, `IALIGN` = 32, little
endian.

**Misaligned accesses** are not supported in hardware. A load or store whose address is not
naturally aligned raises a load or store/AMO address-misaligned exception. A taken branch or jump
to an address that is not 4-byte aligned raises an instruction-address-misaligned exception on
the branch or jump itself.

### 1.1 Synchronous exceptions (M1 to M3)

| Cause | Exception | Raised by | `mtval` |
|---|---|---|---|
| 0 | Instruction address misaligned | taken branch, JAL, JALR | target address |
| 1 | Instruction access fault | fetch outside an executable region | address of the faulting instruction |
| 2 | Illegal instruction | undefined encoding, access to an unimplemented CSR, write to a read-only CSR | instruction bits (see below) |
| 3 | Breakpoint | EBREAK | PC of the EBREAK |
| 4 | Load address misaligned | load | effective address |
| 5 | Load access fault | load outside a readable region | effective address |
| 6 | Store/AMO address misaligned | store | effective address |
| 7 | Store/AMO access fault | store outside a writable region | effective address |
| 11 | Environment call from M-mode | ECALL | 0 |

Priority follows the privileged specification: instruction access fault first; illegal
instruction, instruction address misaligned, ECALL and EBREAK are mutually exclusive for one
instruction; a misaligned load or store takes priority over an access fault on the same access.
**Instruction bits of a short encoding.** An instruction word whose two low bits are not `11` is a
16-bit encoding. The core does not implement any, so it is illegal, and its instruction bits are
the low 16 bits of the word, zero-extended. This applies to `mtval` and to `rvfi_insn` (section
10.1). Every other word, including the prefixes of encodings longer than 32 bits, is reported in
full (decision D-032).

The `mtval` values match the pinned Spike. A directed program raises every cause in lockstep with it
(verification plan TRAP-1).

An instruction that raises an exception does not retire: it does not write its destination,
does not access memory, and does not increment `minstret`. It is still reported on RVFI as a
trap packet (section 10).

**Trap entry:** `mepc` = PC of the trapping instruction, `mcause` = cause, `mtval` as above,
`mstatus.MPIE` = `mstatus.MIE`, `mstatus.MIE` = 0, PC = `mtvec` base. **MRET:** PC = `mepc`,
`mstatus.MIE` = `mstatus.MPIE`, `mstatus.MPIE` = 1. `mstatus.MPP` is hardwired to M.

**FENCE** and **FENCE.I:** see sections 7.6 and 8.7. **WFI** retires as a no-op in M1 to M3.

---

## 2. Platform: memory map, reset, physical memory attributes

The address map follows the layout of Spike's default platform, so the same addresses can be
used in simulation, by OpenSBI in M4, and on the FPGA boards.

| Region | Base | Size (default) | Attributes | Present |
|---|---|---|---|---|
| RAM | `0x8000_0000` | 16 MiB (simulation: `RAM_BYTES`, section 11.5) | read, write, execute, cacheable (M3) | M1 on |
| CLINT | `0x0200_0000` | 64 KiB | read, write, I/O | M4 |
| PLIC | `0x0C00_0000` | 64 MiB | read, write, I/O | M4 |
| UART (16550) | `0x1000_0000` | 4 KiB | read, write, I/O | FPGA builds (section 2.4); M4 in simulation |
| Board outputs | `0x1000_1000` | 4 KiB | read, write, I/O | DE10-Lite build only (section 2.5) |

**Reset:** synchronous, active high (`rst`). After reset the PC is `RESET_PC` = `0x8000_0000`,
all integer registers are 0, and CSRs hold the reset values in section 4.

**Physical memory attributes (PMA).** The core checks every fetch and data address against a
static region table (parameters) *before* issuing the access. An access outside every region,
or with the wrong permission, raises the matching access-fault exception at that point. This
keeps access faults precise without waiting for a memory response. A bus error response
(`i_*_rsp_err`) is therefore never expected for an access that passed the PMA check. In
simulation it is a fatal harness error. In hardware builds, from M3 on, it is handled as
described in section 9.2.

Every region base and size is a multiple of the fetch block (`FETCH_WIDTH*4` bytes), so a fetch
block never straddles a region boundary and one check covers the whole block. From M3 on, bases
and sizes are also multiples of the cache line, so a line fill never crosses a region boundary
either. The parameter check fails elaboration otherwise.

FPGA boards may place RAM differently. Board top-levels translate addresses outside the core,
so the core always sees this map.

### 2.1 System on chip for the DE10-Lite

The FPGA build of Milestone 1 puts the in-order core, on-chip RAM, a UART and one register for the
board's display and LEDs on the MAX 10 of the DE10-Lite. The external SDRAM is not used. Everything
runs on one clock.

```mermaid
flowchart LR
    CORE["inorder_core<br/>RVFI_EN = 0"] -- "imem port" --> RAM["soc_ram<br/>128 KiB, two ports"]
    CORE -- "dmem port" --> DEC{"address"}
    DEC -- "0x8000_0000" --> RAM
    DEC -- "0x1000_0000" --> UART["uart"]
    DEC -- "0x1000_1000" --> OUT["board_output"]
    UART --> TX["UART pin"]
    OUT --> HEX["6 digits, 8 LEDs"]
```

| Module (`rtl/soc`) | Contents |
|---|---|
| `soc_top` | the core, the RAM, the UART, the output register and the address decoder. Nothing in it belongs to one board or vendor, and simulation runs this module |
| `soc_ram` | the RAM (section 2.3) |
| `uart` | the UART (section 2.4) |
| `board_output` | the output register (section 2.5) |
| `de10lite_top` | the pins of the board, the reset (section 2.6) and the digit decoders. Its ports have the names of the board's documentation |

`soc_top` has these parameters and ports:

| Name | Kind | Meaning |
|---|---|---|
| `RAM_BYTES` | parameter, 131072 | size of the RAM, a power of two |
| `RAM_INIT` | parameter, empty | file with the program, one 32-bit word per line in hexadecimal; empty: the RAM has no defined contents |
| `UART_DIVISOR` | parameter, 22 | divisor of the UART after reset (section 2.4) |
| `RVFI_EN` | parameter, 0 | passed to the core |
| `clk`, `rst` | input | clock and synchronous reset |
| `o_uart_tx` | output | serial output, 1 when idle |
| `o_digits` | output, 24 bits | six hexadecimal digits, the rightmost one in the low bits |
| `o_leds` | output, 8 bits | LEDs, 1 = on |

The core gets a region table with two entries, so everything else raises an access fault:

| Region | `PMA_BASE` | `PMA_SIZE` | `PMA_ATTR` |
|---|---|---|---|
| 0: RAM | `0x8000_0000` | `0x0002_0000` | read, write, execute |
| 1: I/O (UART and board outputs) | `0x1000_0000` | `0x0000_2000` | read, write, I/O |

A program can therefore not run from the I/O region. The interrupt lines and the error inputs of the
core are 0.

### 2.2 Rules for everything on the data port

- Each unit is always ready and answers in the cycle after the request, reads and writes alike. The
  data port then has at most one request in flight at each clock edge, and answers stay in order
  without a queue. This is the timing of the memory model in the simulation harness with a delay of
  one cycle, so a program takes the same number of cycles on both.
- Address bit 31 selects the RAM. Otherwise bit 12 selects the output register (1) or the UART (0).
  The region table has already rejected every other address, so the decoder does not look at more
  bits. An assertion checks in simulation that each request lies in one of the two regions.
- A write changes only the bytes whose strobe is set. A read returns the aligned word that contains
  the address (section 3.2). Each byte of an access acts on the register at its own address, so a
  word write to the UART writes four of its registers, all with the DLAB bit from before the write.
- Addresses inside the I/O region without a register read 0, and writes to them do nothing.
- Reads have no side effects.

### 2.3 On-chip RAM

- 32768 words of 32 bits with two ports. The fetch port only reads. The data port reads or writes,
  with a strobe for each byte.
- A write is visible to every request in a later cycle on either port. A fetch of a word in the same
  cycle in which it is written gets the old word, never a mixture. FENCE.I covers this case, because it
  waits for the write before it fetches again (section 7.6).
- The contents are loaded from `RAM_INIT` when the FPGA is configured. **Reset does not restore
  them** (section 2.7).

### 2.4 UART

The UART only sends, with 8 data bits, no parity and 1 stop bit. It has the registers of a 16550 that
a program needs for that, at the addresses of Spike's UART (one byte each, no gaps), so the same
driver works in Milestone 4. Receiving, FIFOs and interrupts are added in Phase 10.

| Offset | DLAB | Read | Write |
|---|---|---|---|
| 0 | 0 | 0 | `THR`: the next byte to send |
| 1 | 0 | 0 | ignored (interrupt enable) |
| 0, 1 | 1 | divisor, low and high byte | the same |
| 2 | any | `0x01`: no interrupt pending, no FIFO | ignored (FIFO control) |
| 3 | any | `LCR`: the value written | `LCR`: bit 7 is DLAB, the other bits are stored and change nothing |
| 5 | any | `LSR`: bit 5 `THRE`, bit 6 `TEMT`, others 0 | ignored |
| 4, 6, 7 | any | 0 | ignored |

- **Bit time.** One bit lasts 16 times the divisor in clock cycles, as on a 16550. The divisor is
  `UART_DIVISOR` after reset: 22 gives 113636 baud at 40 MHz, 1.4% below 115200, which a receiver
  tolerates. A new divisor counts from the next byte that starts. A divisor of 0 counts as 1.
- **Sending.** A byte is a start bit (0), the data bits from bit 0 to bit 7, and a stop bit (1). `THR`
  holds one byte while another is being sent. When the sender is free it takes the byte from `THR`, and
  between two bytes that follow each other directly there is only the one stop bit.
- **Status.** `THRE` is 1 while `THR` is empty. `TEMT` is 1 while `THR` is empty and nothing is being
  sent. A program waits for `THRE` before each byte. A byte written while `THRE` is 0 replaces the one
  that waits, as on a 16550 without FIFO.
- **Reset** sets the line to 1, `LCR` to `0x03` and the status to empty. A byte that is being sent is
  cut off.

### 2.5 Board outputs

One register of 32 bits at `0x1000_1000`. It is 0 after reset, and reads return what was written.

| Bits | Output |
|---|---|
| 23:0 | six hexadecimal digits on the display, bits 3:0 on the rightmost one (`HEX0`) |
| 31:24 | `LEDR7` to `LEDR0` |

`LEDR8` and `LEDR9` and the decimal points stay off. The meaning of the outputs is up to the program;
the benchmarks use those of section 2.7.

### 2.6 Clock and reset of the DE10-Lite

- The whole system runs at 40 MHz. A PLL in `de10lite_top` makes this clock from the 50 MHz oscillator
  of the board (`MAX10_CLK1_50`), which drives nothing else. The core alone reaches 50 MHz on this FPGA, but
  not with block RAM on its ports, because the output of the RAM is much slower than a register
  (`reports/fpga_core_trial.txt`, decision D-070).
- Reset is active while `KEY0` is pressed, while the PLL is not locked, and for at least 16 cycles after
  that. The button and the lock signal are asynchronous. They go through two registers before they are
  used, and `rst` comes from a register of its own, so the core sees a synchronous reset. There are no other
  asynchronous inputs. A bouncing button only repeats the reset.
- The UART output is on a pin of the board's 40-pin header, 3.3 V. The other outputs are the display and
  the LEDs. No output has a timing requirement, so the constraints exclude these paths by name.

### 2.7 Programs for the SoC

There is no host that serves `tohost` (section 6), so a program for the SoC is linked with another
console and exit function. The rest of the program is the same.

- *Console:* each byte is written to `THR` after waiting for `THRE`.
- *End:* `LEDR0` on means that the program ended with code 0, `LEDR1` that it ended with another code. The
  digits show the result of a benchmark in decimal, or the exit code. The program then loops forever.
  `LEDR7` is on from the start of the program to its end.
- *Clock:* a program that turns cycles into seconds is built for 40 MHz. CoreMark's rule of at least 10 seconds
  holds for its long runs, which take more than 500 million cycles.
- *Restart:* pressing `KEY0` starts the program again in the RAM as the last run left it. The startup code
  therefore copies `.data` from a second copy that the program never writes, and clears `.bss`. A run after
  `KEY0` then starts from the same state as the first one. A program that writes to its own code needs a new
  configuration instead.

The timed part of a benchmark uses neither the console nor the outputs, so its cycles and instructions
are those of the run on the simulation harness (verification plan SOC-2).

---

## 3. Core interface

One clock domain (`clk`), synchronous active-high reset (`rst`). All core ports use the
project's naming rules (`i_`/`o_` prefixes).

### 3.1 Parameters (top level)

| Parameter | Default (M1 / M2) | Meaning |
|---|---|---|
| `RESET_PC` | `32'h8000_0000` | PC after reset |
| `FETCH_WIDTH` | 1 / 2 | instructions per fetch block (block is `FETCH_WIDTH*4` bytes, aligned) |
| `NRET` | 1 / 2 | RVFI retire channels (equals commit width) |
| `RVFI_EN` | 1 | 1: drive the RVFI port; 0: tie it to zero and remove its logic (FPGA builds) |
| `NUM_HPM` | 6 / see 5.2 | implemented custom counters, `mhpmcounter3` up |
| `PMA_REGIONS` | 1 | number of regions in the PMA table (section 2) |
| `PMA_BASE` | `32'h8000_0000` | region base addresses, `logic [PMA_REGIONS-1:0][31:0]`, region 0 in the low bits |
| `PMA_SIZE` | `32'h0100_0000` | region sizes in bytes, same type (16 MiB). The simulation top level overrides it with its own `RAM_BYTES` parameter (section 11.5) |
| `PMA_ATTR` | `4'b0111` | region attributes, `logic [PMA_REGIONS-1:0][3:0]`: bit 0 read, bit 1 write, bit 2 execute, bit 3 I/O |
| `IMEM_MAX_OUTSTANDING`, `DMEM_MAX_OUTSTANDING` | 2 | requests in flight per port |

Out-of-order sizes are listed in section 8.1.

### 3.2 Ports

| Port | Dir | Width | Description |
|---|---|---|---|
| `clk` | in | 1 | clock |
| `rst` | in | 1 | synchronous reset, active high |
| `o_imem_req_valid` | out | 1 | fetch request |
| `i_imem_req_ready` | in | 1 | memory accepts the request this cycle |
| `o_imem_req_addr` | out | 32 | fetch block address, aligned to `FETCH_WIDTH*4` |
| `i_imem_rsp_valid` | in | 1 | fetch response |
| `i_imem_rsp_data` | in | `32*FETCH_WIDTH` | fetch block, lowest address in the low bits |
| `i_imem_rsp_err` | in | 1 | bus error (section 2) |
| `o_dmem_req_valid` | out | 1 | data request |
| `i_dmem_req_ready` | in | 1 | memory accepts the request this cycle |
| `o_dmem_req_addr` | out | 32 | byte address |
| `o_dmem_req_we` | out | 1 | 1 = write |
| `o_dmem_req_size` | out | 2 | 0 = byte, 1 = half, 2 = word |
| `o_dmem_req_wdata` | out | 32 | write data, placed on its byte lanes |
| `o_dmem_req_wstrb` | out | 4 | byte enables for writes |
| `i_dmem_rsp_valid` | in | 1 | data response (reads and writes) |
| `i_dmem_rsp_rdata` | in | 32 | the aligned word containing the addressed bytes |
| `i_dmem_rsp_err` | in | 1 | bus error (section 2) |
| `i_irq_m_soft`, `i_irq_m_timer`, `i_irq_m_ext`, `i_irq_s_ext` | in | 1 each | interrupt lines; unused and tied to 0 until M4 (assertion SVA-1 in the verification plan) |
| `o_rvfi_*` | out | section 10 | retirement trace |

### 3.3 Memory interface protocol

Both ports use the same rules:
- A request transfers on a cycle with `valid && ready`. While `valid` is high and `ready` is low,
  the core holds the request stable.
- Every request, read or write, gets exactly one response, and responses return in request
  order. A write response carries no data and confirms the write is visible to later requests on
  either port.
- The core always accepts a response in the cycle it is valid (there is no response `ready`). It
  never has more than `*_MAX_OUTSTANDING` requests in flight, so it always has room for the
  responses.
- A request is in flight from the cycle it is accepted until the cycle its response is
  presented. A response frees its slot in the cycle it is presented: a core at the limit may
  issue a new request in that same cycle, and the memory accepts it if `ready` is high. The
  limit therefore applies to the count at each clock edge, after that cycle's response and
  acceptance. A core that avoids the combinational path from `rsp_valid` to `req_valid` waits
  one cycle instead; both are within the protocol.
- After a flush the core still receives the responses for requests already issued and discards
  them: a fetch response for a block requested before a redirect, and a load response for a load
  squashed after its request. A discarded response never changes state: no register write, no
  wakeup, no fetch-queue entry and no RVFI packet (assertion SVA-4 in the verification plan).
- The instruction and data ports may be connected to the same memory. Ordering between a store
  on the data port and a later fetch is only guaranteed after FENCE.I (sections 7.6 and 8.7).
- From M3 on, L1 caches sit between these ports and AXI4. The core-side protocol does not
  change.

---

## 4. Control and status registers

The CSR set and every write mask below were measured on the pinned Spike, run with
`--isa=rv32im_zicsr_zifencei --priv=m --pmpregions=0 --triggers=0 --wfi-as-nop`, by reading all
4096 CSR addresses and writing all-ones, zero and eight more patterns (two alternating, six
seeded random) to each one that exists (`scripts/spike_csr_probe.py`, output in
`reports/spike_csr_map.txt`). Every existing CSR legalizes bitwise under those patterns: each
bit either follows the written value or keeps a fixed value, so the "Writable bits" column below
describes its write behavior completely. The core implements the
same set with the same behavior, so lockstep co-simulation needs as few sync rules as possible
(section 11). A directed sweep test repeats this measurement against the core (verification plan
CSR-1).

| Address | Name | Reset | Writable bits | Notes | Co-sim |
|---|---|---|---|---|---|
| `0x300` | `mstatus` | `0x0000_1800` | `0x0000_0088` | MIE, MPIE; MPP hardwired to 3 | compare |
| `0x310` | `mstatush` | 0 | none | read-only zero | compare |
| `0x301` | `misa` | `0x4000_1100` | none | read-only (MXL=1, I, M) | rule S6 |
| `0x304` | `mie` | 0 | `0x0000_0888` | MEIE, MTIE, MSIE | compare |
| `0x305` | `mtvec` | 0 | `0xFFFF_FFFD` | bit 1 hardwired 0; MODE bit 0 (vectored mode only changes interrupt entry, M4) | compare |
| `0x320` | `mcountinhibit` | 0 | none | read-only zero: counters cannot be stopped | compare |
| `0x323`-`0x33F` | `mhpmevent3`-`31` | section 5 | none | implemented counters read their fixed event ID; others read zero | rule S2 |
| `0x340` | `mscratch` | 0 | all | | compare |
| `0x341` | `mepc` | 0 | `0xFFFF_FFFC` | | compare |
| `0x342` | `mcause` | 0 | all | all 32 bits stored | compare |
| `0x343` | `mtval` | 0 | all | | compare |
| `0x344` | `mip` | 0 | none | read-only zero in M1 to M3 (no interrupt sources). Spike's default platform reads `0x80` (MTIP from its CLINT); co-simulation runs Spike without it (section 11.1) | compare |
| `0x7A0`-`0x7A3` | `tselect`, `tdata1`-`3` | 0 | none | no triggers: read-only zero, writes ignored | compare |
| `0x7A4` | `tinfo` | 0 | none | read-only zero | compare |
| `0x7A8` | `mcontext` | 0 | `0x0000_003F` | storage only, no function | compare |
| `0xB00`, `0xB80` | `mcycle`, `mcycleh` | 0 | all | cycle counter | rule S1 |
| `0xB02`, `0xB82` | `minstret`, `minstreth` | 0 | all | retired-instruction counter | compare (section 5.1) |
| `0xB03`-`0xB1F`, `0xB83`-`0xB9F` | `mhpmcounter3`-`31`(`h`) | 0 | all (implemented) | section 5 | rule S2 |
| `0xF11` | `mvendorid` | 0 | read-only | | compare |
| `0xF12` | `marchid` | 0 | read-only | no assigned architecture ID | rule S3 |
| `0xF13` | `mimpid` | 0 | read-only | | compare |
| `0xF14` | `mhartid` | 0 | read-only | | compare |
| `0xF15` | `mconfigptr` | 0 | read-only | | compare |

Every other CSR address raises illegal instruction. A write (CSRRW, or CSRRS/CSRRC with a
nonzero `rs1` or immediate) to a read-only address (top two address bits `11`) raises illegal
instruction. Writes to the read-only-zero CSRs in the `0x3xx`, `0x7xx` and `0xBxx` ranges are
ignored, as on Spike.

A CSR write takes effect after the writing instruction. A counter written by an instruction is
not also incremented for that instruction; the next instruction reads the written value.

---

## 5. Performance counters

### 5.1 Standard counters

`mcycle` counts every clock cycle after reset. `minstret` counts retired instructions: an
instruction that raises an exception does not retire and is not counted. Both are 64 bits, read
as low and high halves (`mcycleh`, `minstreth`). Software reads a 64-bit value with the usual
high-low-high loop. Benchmarks read these registers directly in M-mode (there is no Zicntr in
M1 to M3).

`minstret` is architecturally deterministic, so co-simulation compares it with Spike instead of
copying it (section 11.4). `mcycle` depends on timing: before each instruction that accesses it,
co-simulation sets Spike's `mcycle` to the core's value (rule S1).

### 5.2 Custom counters

`mhpmcounter3` up to `mhpmcounter(2+NUM_HPM)` count fixed events. The matching `mhpmeventN`
reads that event's ID (read-only), so a counter's event can always be identified. Counters
above that range, and their event registers, read zero. Counter values depend on timing, so
reads of these registers are synced in co-simulation (rule S2). Writes to them are not compared
in co-simulation: these registers are not on the RVFI port (section 10.1), and on Spike they read
zero whatever is written. Self-checking programs cover them instead (verification plan CNT-3).

M1 events:

| Counter | Event ID | Counts cycles or events of |
|---|---|---|
| `mhpmcounter3` | 1 | load-use stall cycles |
| `mhpmcounter4` | 2 | multiply/divide busy stall cycles |
| `mhpmcounter5` | 3 | fetch stall cycles (no instruction available to decode) |
| `mhpmcounter6` | 4 | data memory stall cycles |
| `mhpmcounter7` | 5 | pipeline flushes from taken branches and jumps |
| `mhpmcounter8` | 6 | pipeline flushes from traps, MRET, FENCE.I and CSR instructions |

**Attribution.** `mhpmcounter3` to `mhpmcounter6` divide the stall cycles by cause: each cycle adds
to at most one of them. When several causes hold in the same cycle, the oldest stalled instruction
decides, so the order is data memory, then multiply/divide, then load-use, then fetch. Cycles in
which decode has no instruction because of an earlier flush count as fetch stalls. An instruction
that waits in EX for the data of a load counts as a data memory stall, so a load-use stall is only
the one cycle that remains when the memory answers at once.
`mhpmcounter7` and `mhpmcounter8` count flush events, not cycles, and are independent of the others
(decision D-036).

The out-of-order core keeps these IDs where they still apply and adds its own (ROB full, each
issue queue full, free list empty, load or store queue full, branch mispredicts). The M2 event
table is fixed in Phase 5 and added here with a decision record.

---

## 6. Host-target interface (HTIF)

Test programs talk to the simulation harness through two 64-bit words in RAM, located by the
ELF symbols `tohost` and `fromhost`. This is the interface used by riscv-tests, the compliance
suite and the project's own firmware (`sw/common/htif.c`). Spike's own HTIF host is not used in
co-simulation: the harness is the only host.

**Requirements on the program.** Both symbols must exist, be 8-byte aligned, and lie in RAM. The
ELF entry point must be `RESET_PC`, because the core always starts there (decision D-026). A
program that breaks either rule fails to load.

**Commands.** The harness watches writes to the low word of `tohost` on the data-memory
interface (so HTIF also works with co-simulation off). It acts when the memory model performs
the write, and at that moment reads the high word from the memory model. A program must
therefore write the high word before the low word, or leave it zero; riscv-tests and
`sw/common/htif.c` keep it zero, and the harness clears both words after each command. The
harness does not know whether a store is speculative: it relies on stores reaching the data port
only after they commit, which both cores guarantee (sections 7.1 and 8.6). A store that reached
the port before committing could end the run or print output for an instruction that is later
squashed. A write of a nonzero value is a command:

| Low word | High word | Meaning | Harness action |
|---|---|---|---|
| bit 0 = 1 | 0 | exit with code `value >> 1` | stop once the RVFI packet of this store has been checked; exit code 0 means pass |
| bit 0 = 0, nonzero | 0 | address of a syscall block of eight 64-bit words: number, a0, a1, a2, ... | run the syscall, then reply |
| anything | nonzero | device command encoding | not supported: fatal harness error |

Supported syscall: `write` (64) to file descriptor 1, printed to the harness console. Any other
syscall number is a fatal harness error. After running a syscall the harness clears `tohost` and
writes 1 to `fromhost`. The program waits for `fromhost` to become nonzero, then clears it. The
harness reads the syscall block and its buffer from the memory model directly.

**End of the run.** The in-order core sends a store to memory before it reports it on RVFI, so when
the exit store is performed, its packet and those of older instructions may still be on their way.
The harness keeps running until the packet of the exit store has been checked, so every instruction
up to and including it is compared. It ignores further HTIF commands during that time. If the packet
does not appear within 1000 cycles, the run ends with a harness error (decision D-034). A build
without the RVFI port has no packets, so its run ends when the exit store is performed.

A run also ends with a failure when it exceeds a cycle limit (harness option), or when a
co-simulation mismatch occurs.

**Co-simulation.** The 16 bytes of `tohost` and `fromhost` form a synced region (rule S4). The
number of polling iterations depends on timing, so Spike's loads from this region return the
core's values and Spike's stores to it are compared with the core's.

**Caches (M3).** With a write-back L1D, `tohost` writes and the syscall block may sit in the
cache. Section 9.2 lists this as an M3 requirement.

---

## 7. Milestone 1: in-order pipeline

### 7.1 Overview

```mermaid
flowchart LR
    IF["IF<br/>PC, PMA check,<br/>imem request"] --> ID["ID<br/>decode, register read,<br/>illegal check, hazards"]
    ID --> EX["EX<br/>ALU, branch resolve,<br/>address, misalign + PMA,<br/>mul/div"]
    EX --> MEM["MEM<br/>commit point:<br/>traps, CSR access,<br/>dmem request"]
    MEM --> WB["WB<br/>load data,<br/>register write,<br/>RVFI"]
    EX -. "redirect (taken branch, jump)" .-> IF
    MEM -. "redirect (trap, MRET, FENCE.I, CSR instruction)" .-> IF
    MEM -. forward .-> EX
    WB -. forward .-> EX
```

| Stage | Work |
|---|---|
| IF | Holds the PC, checks it against the PMA, issues the `imem` request. Next PC is PC+4 (static not-taken prediction). |
| ID | Receives the fetch response, decodes, reads the register file (write-before-read in the same cycle), detects illegal instructions and hazards. |
| EX | ALU, branch and jump resolution, load/store address generation, alignment and PMA checks, multiply/divide. |
| MEM | **Commit point.** An instruction that enters MEM always completes. Traps and MRET are taken here, CSRs are read and written here, and loads and stores issue their `dmem` request here. |
| WB | Receives the load response, writes the register file, and emits the RVFI packet. |

**Fetch unit** (`rtl/inorder/fetch_unit.sv`). It issues one request per instruction and passes the
responses to ID in order.
- *Response buffer.* The buffer has `IMEM_MAX_OUTSTANDING` entries (2), each with the PC, the word
  and a fault flag. A response that arrives while the buffer is empty goes to ID in the same cycle;
  if ID does not take it, it is stored.
- *When a request is issued.* Only while the requests in flight plus the buffered instructions are
  fewer than `IMEM_MAX_OUTSTANDING`, counted at the start of the cycle. Every request in flight then
  has a free entry for its response, however long ID stalls. A response or a stall in the current
  cycle has no effect before the next one, so no input of the port reaches `o_imem_req_valid` or
  `o_imem_req_addr` combinationally (the waiting option of section 3.3). A memory that answers in
  the cycle after the request still gets one request per cycle.
- *Redirect.* The buffer is emptied, a response that arrives in the redirect cycle is dropped, and
  so are the responses to all requests in flight at that point. The unit counts them; responses
  arrive in order, so the oldest ones are the stale ones. ID receives nothing in the redirect cycle.
  The first request for the target is issued in the next cycle, unless an earlier one still waits.
- *Redirect while a request waits for `ready`.* The protocol does not allow the request to change,
  so the old address stays on the bus until it is accepted, and its response is dropped like the
  others. The target is kept and requested after that. If another redirect comes first, its target
  replaces the kept one.
- *Fetch fault.* An address outside every executable region is never sent to memory. Once all
  requests in flight are answered, the unit gives ID an entry with the fault flag, the PC and the
  word 0, and stops until the next redirect. The instructions before the fault therefore reach ID
  first, and a fault on a wrong path disappears with the redirect.
- *Redirect targets* are multiples of 4: a misaligned branch or jump target traps instead (section
  7.3), and `mepc` and the `mtvec` base are aligned.

### 7.2 Hazards and forwarding

- **Forwarding** into EX operands from the EX/MEM register (ALU results) and from WB (ALU
  results and load data). The newest value wins. `x0` is never forwarded. CSR-read results need
  no forwarding, because every CSR instruction restarts the younger instructions (section 7.5).
- **Load-use:** an instruction in ID that reads the destination of a load in EX stalls one cycle.
  It then receives the load data from WB, and waits in EX for as long as the data is not there.
- **Waiting in EX:** the instruction that provides an operand can leave WB while the one that needs
  it still waits in EX. The operand is therefore kept in the ID/EX register as soon as it is
  available.
- **Multiply/divide** work in EX, and younger instructions stall behind them. The unit has a
  valid/ready handshake, and nothing outside it depends on these latencies (decision D-037):
  - A latency of N cycles means that the result is valid N cycles after the cycle in which the
    operation is accepted.
  - *Multiply:* one 33 x 33 bit signed product, 4 cycles. Each operand is extended to 33 bits by
    its sign (MULH, and `rs1` of MULHSU) or by zero (MULHU, and `rs2` of MULHSU). MUL takes the low
    32 bits of the product, the others bits 63:32. The product is a single `*` with pipeline
    registers around it, which synthesis moves into DSP blocks. It is fully pipelined: a new
    multiply can start every cycle. The in-order core never has two in flight; the out-of-order
    core uses this.
  - *Divide and remainder:* one bit per cycle, 33 cycles (one to set up, 32 to divide), with no
    early exit. One at a time: a divide starts when the unit is empty, and nothing starts until its
    result is taken, so results leave in the order in which the operations entered.
  - A flush drops everything in the unit.

  Under
  `RISCV_FORMAL_ALTOPS` the unit computes riscv-formal's alternative operations in one cycle
  (section 12).
- **Memory waits:** if `imem` or `dmem` is not ready, or a response is late, the stages behind it
  stall. Nothing is dropped.
- **Data port:** a load or store sends its request as soon as it is in MEM, also while the
  instruction in WB still waits for its response, and sends it once. It moves to WB when the request
  is accepted and WB is free, and leaves WB with the response. At most two data requests are in
  flight, and a response always belongs to the instruction in WB, so the core needs no buffer for
  data responses. With `DMEM_MAX_OUTSTANDING` = 1 the request waits until WB has its response.
- **Effects:** apart from this request, everything that an instruction changes outside its stage (a
  redirect, a CSR, a counter, a register) happens in the cycle in which it leaves the stage. A stage
  that waits therefore never repeats or loses an effect (decision D-042).

### 7.3 Control flow

Branches and jumps resolve in EX. A taken branch or jump flushes IF and ID (two bubbles) and
redirects fetch. A target that is not 4-byte aligned raises cause 0 on the branch or jump itself.
JALR clears bit 0 of its target, as the ISA requires.

### 7.4 Traps and precise state

All exceptions are known by the end of EX: fetch faults (IF), illegal instructions, ECALL and
EBREAK (ID), misalignment and access faults (EX, from the PMA). An instruction that reaches MEM
with an exception takes the trap there: it does nothing else, younger instructions in IF, ID and
EX are flushed, and fetch restarts at `mtvec`. Older instructions are already in WB and complete
normally. MRET is handled the same way (redirect to `mepc`).

### 7.5 CSR instructions

CSRs are read and written in MEM, so a CSR write never happens for an instruction that is
squashed. Every CSR instruction, read or write, flushes the younger instructions and restarts
fetch after it. They then see any new CSR value (`mtvec`, `mstatus`, the counters), and read
the CSR instruction's result from the register file, so no CSR forwarding path is needed. CSR
instructions are rare, so the cost is small, and the behavior matches the out-of-order core
(section 8.5).

### 7.6 FENCE and FENCE.I

The data path keeps memory in program order, so FENCE is a no-op. FENCE.I waits for the data
port's outstanding writes to complete, then flushes IF, ID and EX and refetches the next
instruction, so later fetches see earlier stores.

---

## 8. Milestone 2: out-of-order core

### 8.1 Parameters

| Parameter | Default | Formal configuration (section 12) |
|---|---|---|
| `FETCH_WIDTH`, `DECODE_WIDTH`, `RENAME_WIDTH`, `COMMIT_WIDTH` | 2 (1 in Phase 5) | 1, then 2 |
| `FETCH_QUEUE_DEPTH` | 8 | 2 |
| `PHYS_REGS` | 64 | 40 |
| `ROB_ENTRIES` | 64 | 8 |
| `BR_CHECKPOINTS` | 4 | 2 |
| `IQ_ALU_DEPTH`, `IQ_BR_DEPTH`, `IQ_MD_DEPTH`, `IQ_MEM_DEPTH` | 16, 8, 4, 8 | 2 each |
| `NUM_ALU` | 2 | 2 |
| `LQ_ENTRIES`, `SQ_ENTRIES` | 16, 16 | 2, 2 |

### 8.2 Overview

```mermaid
flowchart LR
    F["Fetch<br/>aligned block"] --> FQ["Fetch queue"]
    FQ --> D["Decode"]
    D --> R["Rename<br/>RAT, free list,<br/>checkpoints"]
    R --> DS["Dispatch"]
    DS --> ROB["ROB"]
    DS --> IQA["IQ ALU"]
    DS --> IQB["IQ branch"]
    DS --> IQM["IQ mul/div"]
    DS --> IQL["IQ memory"]
    DS --> LSQ["Load queue,<br/>store queue"]
    IQA --> ALU0["ALU 0"] & ALU1["ALU 1"]
    IQB --> BRU["Branch unit"]
    IQM --> MDU["Mul/div unit"]
    IQL --> AGU["Address<br/>generation"] --> LSQ
    ALU0 & ALU1 & BRU & MDU & LSQ --> PRF["Physical<br/>register file"]
    PRF --> IQA & IQB & IQM & IQL
    ROB --> C["Commit"]
    C --> LSQ
    BRU -. "mispredict: restore checkpoint" .-> R
    C -. "exception / serialize: flush" .-> F
```

### 8.3 Front end, decode and rename

- **Fetch** requests one aligned block of `FETCH_WIDTH` instructions per cycle. Instructions
  before the PC in the block are dropped. Until M3 the next block is the sequential one (static
  not-taken); redirects come from decode (JAL), from the branch unit and from commit.
- **JAL** is resolved at decode. Its target (PC + immediate) is known from the instruction alone,
  so decode redirects fetch to it and drops the younger instructions already fetched. JAL cannot
  mispredict after that, so it takes **no checkpoint and no branch-unit slot**. With `rd` ≠ `x0`
  it is dispatched to the ALU queue as an operation that writes PC+4 and has no register
  sources; with `rd` = `x0` it is complete at dispatch. A JAL whose target is not 4-byte aligned
  does not redirect: it is marked with exception cause 0 and traps when it reaches the ROB head.
- **Rename** maps up to `RENAME_WIDTH` instructions per cycle. Within a group, a later
  instruction's source that names an earlier instruction's destination takes that instruction's
  new physical register (intra-group bypass). Destination `x0` is never renamed.
- **Register alias table (RAT):** the speculative RAT is updated at rename. The committed RAT is
  updated at commit and holds the architectural state.
- **Free list:** a circular buffer of free physical registers. Rename takes from the head. Commit
  returns the *previous* mapping of each committed destination. At reset, `x1`-`x31` map to
  physical registers 1 to 31, `x0` maps to physical 0 (hardwired zero, never freed), and the free
  list holds the rest.
- **Branch checkpoints:** each in-flight conditional branch or JALR (not JAL) saves the
  speculative RAT and the free list head pointer **as they are after the branch's own rename**.
  The checkpoint therefore includes a JALR's own `rd` mapping and register allocation. In a
  2-wide group, a branch in slot 1 saves the state after both slots; a branch in slot 0 saves
  the state after slot 0 only, which is the RAT before the group with slot 0's update applied,
  and the head pointer advanced by slot 0's allocation only. Dispatch stalls when all
  `BR_CHECKPOINTS` are in use. On a mispredict, both are restored in one cycle and the younger
  instructions are squashed. The branch itself is older than the mispredict point and stays in
  flight with its mapping intact; registers allocated by younger instructions return to the free
  list because the head pointer moves back.
- **One checkpoint per rename group:** if a rename group holds two conditional branches or
  JALRs, the group is split: the instructions up to and including the first one rename in this
  cycle, and the second one starts the next group. The RAT then needs one checkpoint write port,
  the branch queue one dispatch port, and the slot-0 intermediate state is needed for one slot
  only. Two such branches in the same aligned fetch block are uncommon, so the cost is small;
  Phase 6 measures it.
- **Exceptions and other commit-time flushes** copy the committed RAT into the speculative RAT
  and set the free list head to its committed position.

### 8.4 Issue, wakeup and select

- Separate issue queues for ALU (shared by `NUM_ALU` units), branch, multiply/divide and memory
  (address generation). Each queue selects the **oldest ready** entry per functional unit per
  cycle, using ROB age.
- **Wakeup:** a single-cycle ALU op broadcasts its destination tag when it is selected, so a
  dependent ALU op can be selected in the next cycle (back-to-back). Multi-cycle units broadcast
  when their result is known to be ready.
- **Loads** wake their dependents only when the load data is available. There is no speculative
  load wakeup or replay in M2. This can be revisited in M3 with measurements.
- An issue queue never selects an entry with an operand that is not ready (formal property,
  section 12.3).

### 8.5 Reorder buffer and commit

- `ROB_ENTRIES` entries, allocated in program order at dispatch, up to `COMMIT_WIDTH` committed
  per cycle in order.
- An instruction commits when it is complete and every older instruction has committed.
  Exceptions are recorded in the entry and taken only when it reaches the head: precise state.
- **Serializing instructions** (CSR accesses, ECALL, EBREAK, MRET, FENCE, FENCE.I, WFI, and in M4
  SFENCE.VMA and all atomics) wait until they are at the head of the ROB and the store queue has
  drained, execute alone, commit alone, and then flush the younger instructions and refetch. This
  gives counters, CSRs and traps the same simple semantics as the in-order core (`minstret` read
  at the head sees exactly the older retired instructions).
- RVFI packets are produced at commit only (section 10).

### 8.6 Load/store unit

- **Store queue:** stores get an entry at dispatch, their address and data when they execute,
  and write memory only after they commit, oldest first.
- **Load queue:** loads get an entry at dispatch. A load issues only when the addresses of all
  older stores are known (conservative disambiguation). It then takes data from the youngest
  older store that fully covers it (store-to-load forwarding), or from memory if no older store
  overlaps. A partial overlap makes the load wait until that store has written memory.
- A memory-dependence predictor is an optional later improvement and needs its own spec change.
- Loads may execute speculatively. A load squashed by a mispredict discards its response.
- Accesses to I/O regions (section 2) execute only at the head of the ROB, because a read can
  have side effects.

### 8.7 FENCE.I

FENCE.I is serializing: at the head, it waits for the store queue to drain and the data port's
writes to complete, then flushes the core and refetches. From M3 on it also writes back the L1D
and invalidates the L1I (section 9.2).

### 8.8 Hooks for the A extension (built in M4)

The load/store unit and commit logic are built in M2 so that M4 can add LR/SC and AMOs without
restructuring the queues:
- **Entry type field.** Load-queue and store-queue entries carry a type field from M2 (load,
  store; M4 adds LR, SC, AMO). Atomics occupy one store-queue entry (and one load-queue entry
  for LR and AMOs), so queue capacity and ordering logic do not change.
- **Commit-time memory port.** The store-drain path is a small state machine that can perform a
  read, a write, or a read followed by a write while holding the data port (no other request
  between them). In M2 it only writes. M4 uses the read-modify-write sequence for AMOs, with the
  ALU operation done in the LSU.
- **Execute at head.** LR, SC and AMOs are serializing (section 8.5): they run at the head of
  the ROB with the store queue drained, so `aq`/`rl` ordering holds trivially on a single hart,
  and no younger load can have read a stale value (younger instructions are refetched).
- **Reservation register.** One reservation (address, valid) lives in the LSU. LR sets it. SC
  checks and clears it, and writes 0 (success) or 1 to `rd` at commit. Traps and MRET clear it.
  M4 may also clear it on other events the ISA allows, which co-simulation handles with rule S7.
- **Exceptions.** A misaligned atomic raises store/AMO address misaligned (LR raises load
  address misaligned), checked at address generation like other accesses.
- **No bus atomics.** The memory interface needs no atomic operations while the core is the
  only bus master.

### 8.9 RVFI on the out-of-order core

Each ROB entry has an RVFI side record (PC, instruction, source register values, result, memory
address, masks and data, next PC, trap). It is filled as the instruction executes and emitted at
commit. The side records exist only when `RVFI_EN` = 1, so they cost nothing in FPGA builds.

---

## 9. Milestones 3 and 4 (preliminary)

### 9.1 Branch prediction (M3)

gshare (then TAGE), a BTB and a return address stack. Predictor tables and the BTB are trained
at commit. Global history is updated speculatively at fetch and repaired from the branch
checkpoint on a mispredict. The exact pipeline placement is fixed in Phase 8.

### 9.2 Caches and memory (M3)

- Set-associative L1I and L1D outside the core boundary, between the core ports (section 3.2) and
  AXI4. The L1D is write-back, write-allocate. Blocking first; MSHRs are a stretch goal.
- FENCE.I writes back dirty L1D lines and invalidates the L1I before refetching.
- The HTIF words and the syscall buffers must be visible to the harness: either the region of the
  `.tohost` section is uncacheable (PMA table), or the harness reads memory through the caches.
  This is decided in Phase 9.
- A bus error on a load or fetch becomes a precise access fault, recorded in the ROB. A bus error
  on a committed store cannot be precise; in simulation it is a fatal harness error, and the
  hardware handling is decided in Phase 9.

### 9.3 Privileged system (M4)

S and U modes, Sv32 with I-TLB and D-TLB and a page-table walker, SFENCE.VMA, the A extension
(section 8.8), CLINT, PLIC and a UART at the addresses in section 2. Interrupts are taken at the
commit boundary of the ROB head. The CSR table in section 4 is extended in Phase 10, again
measured against Spike in the matching configuration.

---

## 10. RVFI retirement port

### 10.1 Signals

The core drives the RISC-V Formal Interface (RVFI) as defined by riscv-formal
(`docs/source/rvfi.rst` and `docs/source/csrs.rst` in the pinned submodule). Inside the core the ports carry the project's `o_` prefix
(`o_rvfi_valid`, ...). The riscv-formal wrapper and the harness connect them to the standard
names. `NRET` channels are packed side by side; channel 0 is the oldest instruction in a cycle.

| Signal | Width | Content |
|---|---|---|
| `rvfi_valid` | `NRET` | channel holds a retired (or trapped) instruction |
| `rvfi_order` | `64*NRET` | instruction index: 0, 1, 2, ... with no gaps or repeats |
| `rvfi_insn` | `32*NRET` | instruction word; for a 16-bit encoding (low bits not `11`), its 16 bits, zero-extended (section 1.1) |
| `rvfi_trap` | `NRET` | the instruction raised an exception |
| `rvfi_halt` | `NRET` | 0 (the core never halts) |
| `rvfi_intr` | `NRET` | first instruction of an interrupt handler (0 until M4) |
| `rvfi_mode` | `2*NRET` | privilege mode (3 until M4) |
| `rvfi_ixl` | `2*NRET` | 1 (XLEN 32) |
| `rvfi_rs1_addr`, `rvfi_rs2_addr` | `5*NRET` | source registers read (0 if unused) |
| `rvfi_rs1_rdata`, `rvfi_rs2_rdata` | `32*NRET` | their values |
| `rvfi_rd_addr` | `5*NRET` | destination (0 if none or `x0`) |
| `rvfi_rd_wdata` | `32*NRET` | value written (0 when `rd_addr` is 0) |
| `rvfi_pc_rdata`, `rvfi_pc_wdata` | `32*NRET` | PC of the instruction, PC of the next instruction |
| `rvfi_mem_addr` | `32*NRET` | byte address of the access |
| `rvfi_mem_rmask`, `rvfi_mem_wmask` | `4*NRET` | bytes read, bytes written |
| `rvfi_mem_rdata`, `rvfi_mem_wdata` | `32*NRET` | data read (before), data written (after) |
| `rvfi_csr_<name>_{rmask,wmask,rdata,wdata}` | `32*NRET` each | for `mstatus`, `misa`, `mie`, `mtvec`, `mscratch`, `mepc`, `mcause`, `mtval`, `mip` |
| `rvfi_csr_mcycle_*`, `rvfi_csr_minstret_*` | `64*NRET` each | full 64-bit counter; an access to `mcycleh` or `minstreth` uses bits 63:32 of the same fields, as riscv-formal defines for RV32 |

### 10.2 Conventions

- **Unaligned memory field:** `RISCV_FORMAL_ALIGNED_MEM` is not set. `rvfi_mem_addr` is the
  address of the lowest byte accessed and the masks start at bit 0.
- **Trap packets:** a trapping instruction is reported with `rvfi_trap` = 1, `rd_addr` = 0, no
  memory masks, and `rvfi_pc_wdata` = the trap handler address. It has an order index but does
  not increment `minstret`. Its CSR fields show the trap entry writes (CSR rule W2 below). An
  instruction access fault reports `rvfi_insn` = 0, because no instruction was fetched.
- **CSR fields.** These rules follow the pinned riscv-formal: the `csrw` check
  (`checks/rvfi_csrw_check.sv`) and the counter semantics in `docs/source/csrs.rst`. Co-simulation
  (section 11.2) compares exactly the fields they define.
  - *R1, read side.* On every packet, every CSR on the port except the two counters reports
    `rmask` = all ones and `rdata` = its value before the instruction. `misa` is needed on every
    packet: riscv-formal's `insn` check requires the `misa` bits an instruction depends on (bit 2,
    which sets the branch target alignment, for every branch and jump).
  - *R2, counters.* `mcycle` and `minstret` report `rmask` = all 64 bits and `rdata` = the full
    64-bit value before the instruction on every packet of a CSR instruction that addresses the
    counter's low or high half, and `rmask` = 0 on all other packets. The value before the
    instruction is what the instruction reads.
  - For a CSR instruction with `rd` ≠ `x0`, the addressed 32 bits of `rdata` equal `rd_wdata`.
  - *W1, explicit CSR write.* CSRRW and CSRRWI always write; CSRRS, CSRRC, CSRRSI and CSRRCI
    write when their `rs1` field is nonzero. The written CSR reports `wmask` = all ones over the
    addressed 32 bits (bits 31:0 of a counter for `mcycle` or `minstret`, bits 63:32 for
    `mcycleh` or `minstreth`, the other half 0) and `wdata` = the value the instruction writes,
    **before legalization**: the operand for CSRRW(I), `rdata | operand` for CSRRS(I),
    `rdata & ~operand` for CSRRC(I). The legalized value (read-only bits, WARL fields) is what
    later reads return, and it appears as `rdata` on the next packet (rule R1). riscv-formal
    requires the unlegalized value: its `csrw` check asserts that every bit the instruction sets
    or clears appears set or cleared in the reported write, including bits the CSR cannot hold.
  - *W2, trap entry and MRET.* Trap entry reports `mepc`, `mcause`, `mtval` and `mstatus` with
    `wmask` = all ones and `wdata` = the value after trap entry. MRET reports `mstatus` the same
    way. These values come from the hardware and are already legal.
  - *W3, nothing else.* Counter increments are never reported as writes: a packet that does not
    write a counter explicitly has `wmask` = 0 for it, and `wdata` = `rdata` where `rmask` is set.
    Counters increment between instructions. A CSR instruction that traps reports only the trap
    entry writes (W2).
  - *M4.* Where the trap entry writes of an interrupt are reported (the interrupted instruction
    has no packet) is decided in Phase 10 (section 13).
- **Interrupts (M4):** the interrupted instruction is not reported. The first handler instruction
  has `rvfi_intr` = 1.
- **No rollback:** packets are only produced at commit, so `RISCV_FORMAL_ROLLBACK` is not used.
- **Order** is counted at commit, which is program order.
- **Channels (`NRET` > 1):** the valid channels in a cycle are contiguous from channel 0, and
  `rvfi_order` increases by one from each valid channel to the next, so channel 0 holds the
  oldest instruction. When two channels write the same register, the higher channel is the
  younger one, which is riscv-formal's rule for resolving that case. A trap packet is the youngest
  valid channel in its cycle, because the younger instructions are flushed. A serializing
  instruction (section 8.5) is the only valid channel in its cycle. An assertion checks these
  rules (verification plan SVA-2).
- **Disabled port:** with `RVFI_EN` = 0, every RVFI output is constant zero.

---

## 11. Co-simulation contract

The Verilator harness links Spike (`libriscv`) and steps it once for every RVFI packet. This
section fixes what is compared and the only cases where Spike's state is overridden; section 11.5
describes the harness.

### 11.1 Spike configuration

- ISA `rv32im_zicsr_zifencei`, privilege `m`, 0 PMP regions, 0 triggers, WFI as no-op (M1 to
  M3): the flags used for `reports/spike_csr_map.txt`.
- **No platform devices.** The harness constructs Spike's processor with no devices (section
  11.5). It then has no boot ROM at `0x1000`, no debug module at `0x0`, and no CLINT, PLIC or
  UART, so its `mip` reads 0 like the core's, and accesses to those ranges fault on both.
  Verification plan INF-7 checks the result in the harness.
  - No fallback is needed for any of them: section 11.5 describes how the harness leaves them out.
- **Memory.** Spike's RAM is exactly the core's RAM region: `-m0x80000000:<RAM_BYTES>` on the
  command line, `cfg_t::mem_layout` in the harness. Spike's default of 2 GiB would let an access
  past the end of the core's RAM succeed on Spike while it faults on the core.
- Start state copies the core's reset state: PC = `RESET_PC`, all registers 0, CSR reset values
  from section 4. With no boot ROM, Spike starts directly at `RESET_PC` (its boot ROM would
  otherwise run first and set `a0` and `a1`).
- The program is loaded into both memories from the same ELF.

### 11.2 Per-packet comparison

Packets are processed in `rvfi_order` order, which within a cycle is channel 0 first (section
10.2). For every packet the harness applies any sync rule that acts before the step (S1), records
Spike's CSR values, steps Spike once, applies the rules that act after the step (S2 to S6), and
then compares:
- PC (`pc_rdata`), instruction word, next PC (`pc_wdata`);
- trap flag;
- destination register number and value;
- source register values: `rs1_rdata` and `rs2_rdata` against Spike's registers `rs1_addr` and
  `rs2_addr` before the step. For address 0 the value must be 0. The addresses themselves are not
  compared, so a source wrongly reported as `x0` is left to riscv-formal (section 12.1);
- memory access: address, read/write masks, write data (and read data outside synced regions);
- the RVFI CSR fields, by the rules in section 10.2:
  - R1 and R2: `rdata` of every CSR whose `rmask` is set, against Spike's value before the
    step. This is where the legalized result of an explicit write is compared: it is the next
    packet's `rdata`.
  - W1: for an explicit CSR write, `wmask` covers exactly the addressed 32 bits, and `wdata` equals
    the unlegalized value computed from Spike's state before the step (the CSR value and the
    source register or immediate).
  - W2: on a trap or MRET, `wdata` of `mepc`, `mcause`, `mtval` and `mstatus` against Spike's
    values after the step.
  - W3: `wmask` is 0 for every other CSR and packet.

The first difference stops the run. The harness prints both traces for the last 32 packets and
the mismatching fields.

### 11.3 Sync rules

These are the only cases where the harness changes Spike's state to match the core. Every
override is written to the run log as one line:
`SYNC <order> <pc> <rule> <target> <core value> <spike value>`. The run summary counts overrides
per rule, so a synced instruction is never silent.

| Rule | When | Action |
|---|---|---|
| S1 | any CSR instruction that addresses `mcycle` or `mcycleh` (read, write or both) | **before** stepping Spike, set Spike's 64-bit `mcycle` to the core's `rvfi_csr_mcycle_rdata`, the value before the instruction (rule R2 in section 10.2). Spike then computes the value read, the read-modify-write result and the value written itself, and all of them are compared under section 11.2 with no further rule. The harness sets the value without marking the counter as written by software, so Spike's own write by this instruction still suppresses that instruction's increment, as the ISA requires |
| S2 | read of an implemented `mhpmcounterN`(`h`) or `mhpmeventN` | copy the core's `rd` value into Spike's `rd`. Writes to these registers are not compared: they are not on the RVFI port (section 10.1), and Spike's copies read zero. Self-checking programs check them (verification plan CNT-3) |
| S3 | read of `marchid` | copy the core's `rd` value (Spike reports its own architecture ID, 5) |
| S4 | load from a synced region: I/O regions (section 2) and the HTIF words (section 6) | Spike's load returns the core's `rvfi_mem_rdata` through a device model, so sign extension and `rd` are computed by Spike. Stores to these regions are compared, not applied. |
| S5 | M4 only (preliminary, D-022): every read of `mip` or `sip` | copy the device-driven pending bits MSIP, MTIP and MEIP from the core's `rd` value into **Spike's `rd` only**, never into Spike's `mip` state, so Spike never sees a pending interrupt of its own (interrupts reach Spike only through S8). The bits software can write (SSIP, STIP) come from Spike and are compared. SEIP cannot be taken from `rd`: the value read is the OR of the software-writable SEIP bit and the PLIC's line, so `rd` does not show which one is set. Phase 10 takes the PLIC's line from a separate harness signal. In M1 to M3 `mip` reads 0 on both and is compared (section 11.1) |
| S6 | any CSR write to `misa` | after the step and before the comparison, restore Spike's `misa` to the core's value (Spike lets software clear the M bit; the core's `misa` is read-only). The write itself is still compared (rule W1: the unlegalized value is the same on both) |
| S7 | M4: SC whose result differs because the core dropped its reservation | clear Spike's reservation before stepping, so its SC fails the same way |
| S8 | M4: interrupt taken (`rvfi_intr` = 1) | raise the same interrupt in Spike at the same instruction boundary, then compare `mcause` and `mepc`. Spike's own interrupt sources are disabled, so Spike never takes an interrupt by itself. |

Any CSR that Spike and the core disagree on and that is not listed here is a mismatch. A new sync
rule is a change to this specification and gets its own decision record, because every rule
removes something from the comparison.

### 11.4 Counters compared, not synced

`minstret` is defined by the ISA (instructions retired), so it is compared like any other
register. A difference is a bug in the core or in Spike, and is logged as one.

### 11.5 Harness

The Verilator harness (`tb/harness`) runs one program on the core under test, with Spike in
lockstep unless co-simulation is turned off.

**Command line.** `Vtb [options] <program.elf> [+plusargs]`. Plusargs are passed to the
simulation.

| Option | Default | Meaning |
|---|---|---|
| `--trace FILE` | none | write every RVFI packet to FILE (format below) |
| `--coverage FILE` | none | write the functional coverage counts to FILE at the end of the run. Only for a build with coverage (`make -C tb/harness coverage`); an error for any other |
| `--max-cycles N` | 1000000 | cycle limit; reaching it ends the run with status 2 |
| `--seed N` | 1 | seed of the memory models' random ready and latency |
| `--ram-bytes N` | the build's `RAM_BYTES` (16 MiB) | RAM size of the memory model and of Spike; a multiple of 4096 with co-simulation. A core with a PMA table has its RAM size fixed when it is built, so for such a build any other value is an error (decision D-033). The stub core has no PMA table and accepts any size |
| `--imem-ready P`, `--dmem-ready P` | 0.7 | probability that a port's `ready` is high in a cycle |
| `--imem-lat MIN:MAX`, `--dmem-lat MIN:MAX` | 1:4 | response latency range in cycles |
| `--load-only` | | load the ELF, print its entry point, HTIF words and segments, and exit |
| `--no-cosim` | | run without Spike. Required for a build without the RVFI port (`RVFI_EN` = 0), which has nothing to compare; such a build also rejects `--trace` |
| `--num-hpm N` | 6 | implemented custom counters, for rule S2 |
| `--no-sync RULE` | | disable sync rule S1, S2, S3, S4 or S6; for testing the harness only |
| `--drive-irq LINE` | | hold interrupt input `m-soft`, `m-timer`, `m-ext` or `s-ext` at 1 after reset, to show that assertion SVA-1 fires; for testing the harness only |

**Exit status.**

| Status | Meaning |
|---|---|
| 0 | the program exited with code 0 (pass) |
| 1 | the program exited with a nonzero code |
| 2 | the cycle limit was reached |
| 3 | harness error: bad ELF or option, memory protocol violation, bus error, unsupported HTIF command, RVFI stream error (section 10.2 channel and order rules) |
| 4 | co-simulation mismatch |
| 5 | an assertion failed in the simulation (SVA, `$error` or `$fatal`) |

A mismatch, stream error or memory protocol error found in a cycle is reported before an assertion
that fails at the clock edge ending that cycle. After a stream or protocol error the harness still
completes that clock edge, so that the simulator prints any assertion that fails there too. The
simulator prints its own message for a failed assertion on standard output.

**Output.** The program's console output goes to standard output. Harness messages go to
standard error, each line starting with `harness:`: one `SYNC` line per override (section
11.3), the mismatch report, memory port statistics, a co-simulation summary (packets compared,
overrides per rule, and how many of the packets are retired instructions and how many are traps) and
the result line.

**Mismatch report.** The first packet with a difference stops the run. The report names the
packet (`MISMATCH at #<order> ch<channel> pc=<pc>`), lists every differing field as
`<field>: core <value> spike <value>` (CSR fields with the rule that applies, for example
`csr.mtvec.wdata (W1)`), then prints the last 32 packets of the core's trace and of Spike's.

**Trace format.** One line per packet, fields separated by one space:
`#<order> ch<channel> pc=<pc_rdata> next=<pc_wdata> insn=<insn>
rd=x<n>:<rd_wdata> rs1=x<n>:<rs1_rdata> rs2=x<n>:<rs2_rdata>`, then
`mem=-` or `mem=<r|w|rw>@<addr>:<rmask>/<wmask>:<rdata>/<wdata>`, then the flags `trap`, `intr`,
`halt`, `mode=<m>` and `ixl=<x>` when set or different from the M1 values (mode 3, ixl 1), then
`csr.<name>=<rmask>/<wmask>:<rdata>/<wdata>` for every CSR whose `rmask` or `wmask` is nonzero.
Values are lowercase hexadecimal without a prefix: 8 digits for 32-bit values, 16 for the
counters, 1 for memory masks. Spike's packets in a mismatch report use the same format.

**Spike in the harness.** The harness constructs Spike's processor directly and is its only
memory system, so Spike has no device tree, boot ROM, debug module, CLINT, PLIC or UART: every
access outside RAM faults on Spike, and its `mip` reads 0 (section 11.1, verification plan
INF-7). Spike has its own copy of RAM, loaded from the same ELF.
The HTIF words of rule S4 lie inside RAM: Spike reaches every 4 KiB page that holds one of them
through the harness's device path instead of direct memory access. On those pages, accesses
outside the HTIF words behave as RAM; loads from the HTIF words return the core's
`rvfi_mem_rdata`, and stores to them are compared but not applied.

---

## 12. Formal verification configuration

### 12.1 riscv-formal

riscv-formal runs on every core version through the RVFI port, with a checks configuration per
core under `tb/formal/`. The checks are bounded model checks: they prove the property for all
input sequences up to the configured depth.

| Setting | Value |
|---|---|
| `isa` | `rv32im` |
| `nret` | 1 (in-order, OoO Phase 5), 2 (OoO Phase 6 on) |
| `RISCV_FORMAL_ALTOPS` | set: multiply/divide replaced by riscv-formal's alternative operations |
| `RISCV_FORMAL_PMA_MAP` | the region table of section 2, written separately for the proofs (`tb/formal/pma_map.sv`): an instruction fetched from outside RAM, and a load or store outside RAM, must trap. A misaligned data access counts as not allowed at any address, because the core traps on it (section 1.1) while riscv-formal's instruction models would let it succeed |
| register file | the real one; it is not replaced by a black box |
| memory | unconstrained `imem`/`dmem` responses within the protocol of section 3.3, without bus errors. For `liveness` and `hang` only: a request waits at most one cycle for `ready`, and a response at most one cycle longer than the earliest possible one |
| checks | `insn` (every instruction), `reg`, `pc_fwd`, `pc_bwd`, `unique`, `causal`, `causal_mem`, `ill`, `liveness`, `hang`, `cover`, and the CSR checks below |
| CSR list | given explicitly in the `[csrs]` section of the checks configuration: the CSRs on the RVFI port (section 10.1). riscv-formal's `csr_spec` default set is not used, because it expects RVFI CSR fields for every `mhpmcounter`, `mhpmevent` and identification CSR, which the CSR sweep (verification plan CSR-1) covers in co-simulation instead |
| `csrw` | every listed CSR: the RVFI CSR fields agree with the instruction's effect |
| `csr_ill` | the `[illegal_csrs]` section: one unimplemented address from each address block (PMP, supervisor, user counters, custom ranges and the others), read and write, and the read-only identification CSRs, write only. The sweep of all 4096 addresses is done in co-simulation (verification plan CSR-1) |
| `csrc_inc` | `mcycle`, `minstret`: a later read of the low half is not smaller than an earlier read, or, if the earlier instruction also wrote the counter, not smaller than the value written (`checks/rvfi_csrc_inc_check.sv`). The check assumes every CSR write in the trace also reads (`rd` ≠ `x0`) and that the written value has bit 31 clear |
| `csrc_upcnt` | `mcycle`, `minstret`: in a trace where the counter is never written, a later read of the low half is strictly greater than an earlier one (`checks/rvfi_csrc_upcnt_check.sv`). This holds for `minstret` as well, because the earlier reading instruction itself retires. The check assumes the earlier read is below `0xF000_0000`, so it never sees the low half wrap |
| `csrc_const` | `misa` = `0x4000_1100` |
| `csrc_zero` | reserved bits of `mstatus` |
| `csrc_any` | `mscratch` |

Both counter checks read only the low halves (`mcycle`, `minstret`), compare only 32 bits, and
never see a carry. The high halves and the carry between halves are covered by `csrw` (rules W1
and W3 in section 10.2), by co-simulation (rule S1 and the `minstret` comparison) and by the
self-checking counter programs (verification plan CNT-1, CNT-2).

**Depths** are set per core, in Phase 3 (in-order) and Phase 5 (out-of-order), from cover traces.
Most assertions of riscv-formal hold under a condition, for example "if the register was written
before". If the depth is too small for the condition to come true, the check passes without having
tested anything, and SymbiYosys does not report it. Every check therefore has a depth guard, which
runs with it:
- Every assertion of the check becomes a cover statement and must be reached at the depth of the
  check. An assertion that this core can never reach is listed with the reason, and the list must be
  exact.
- The trace that reaches it must have gone through the slow memory paths first: a request that
  waits, a late response and two requests in flight on each port, a fetch response that is dropped
  after a redirect, and an instruction that uses the result of the load just before it. For
  `liveness` and `unique` they come before the trigger cycle, for `hang` before the check starts.

**Free values.** To keep the proofs short, values that a check does not depend on lose their driver
and can take any value in any cycle, for example the ALU result in the register check
(`CUTS` in `tb/formal/check_list.py`). The core can then do everything that the real one does and
more, so what is proved holds for the real core. The depth guard always runs on the unchanged core.

**Every check can fail.** Each check also runs at the same depth on a core with one error, and must
fail in one of its own assertions. The consistency checks have an error aimed at each of them.

The report (`reports/formal_inorder.txt`) gives the depth, results, times and errors found, and names
the tree of the RTL.

### 12.2 Reduced out-of-order configuration

The full out-of-order core is too large for bounded checks at a useful depth. riscv-formal runs on
the same RTL with the reduced parameters in section 8.1 (ROB 8, 40 physical registers,
2-entry queues, 2 checkpoints). `NUM_ALU` stays 2, as in the default configuration, so the
two-unit select logic and the wakeup paths between the two ALUs are proved as they are built. If
the proofs become too slow with two ALUs, that is recorded as a gap in the verification plan at
that point. Every structure keeps the same logic. Only its size changes, and
each size stays large enough to exercise full, empty, wrap-around and checkpoint-exhaustion
cases. Cover properties show that these cases are reached within the check depth: ROB full, ROB
pointer wrap-around, each issue queue full, load and store queue full, free list empty, and all
checkpoints in use (verification plan FORM-2). A case that is not reached within the depth means
the depth or the reduced sizes are wrong. The default configuration is covered by co-simulation
and by the block-level proofs below.

### 12.3 Block-level properties (SymbiYosys)

Proved with k-induction where it converges, otherwise bounded, on both the default and the
reduced sizes:
- No physical register is both free and mapped (speculative or committed RAT).
- The free list never loses or duplicates a register: every physical register is in exactly one
  of the free list, the committed RAT, or the destination of an in-flight instruction.
- The ROB commits in order, never commits an incomplete entry, and its occupancy count matches its
  pointers.
- An issue queue never selects an entry with an operand that is not ready.
- A checkpoint restore returns the RAT and free list to exactly the state after the branch's own
  rename (section 8.3), in either slot of a group.
- The store queue writes memory in program order and only for committed stores.

---

## 13. Open items

| Item | Decided in |
|---|---|
| riscv-formal depths per check, out-of-order core | Phase 5 |
| Vivado accepting the packed-array PMA parameters (section 3.1, decision D-033). Tried as soon as Vivado is installed; if it rejects them, the parameter types change | Phase 4 |
| M2 performance counter events | Phase 5 |
| Predictor placement and timing | Phase 8 |
| HTIF visibility with caches; store bus errors in hardware | Phase 9 |
| M4 CSR set, interrupt delivery details, reservation-loss events | Phase 10 |
| M4: the `time` CSR and how its reads are synced; whether Spike takes an interrupt from a software-written pending bit at the same boundary as the core | Phase 10 |
| M4: the harness signal that gives the PLIC's part of SEIP for rule S5; where the trap entry writes of an interrupt appear on RVFI | Phase 10 |
| M4: interrupts and the data request. A load or store sends its data request from MEM, possibly several cycles before it commits (section 7.2). An interrupt must therefore never be taken on an instruction whose request has already been sent: the access would happen, and happen again when the instruction is restarted after the handler. The interrupt is taken on an instruction that has not sent a request, or waits until the instruction has committed. The same holds for the out-of-order core's I/O loads and AMOs, which access memory at the ROB head | Phase 10 |
| M4: load data of an instruction that both reads and writes memory (AMOs). The checker reads Spike's load data from Spike's RAM after the step, which by then holds the value the instruction wrote, so the `mem_rdata` comparison would be wrong. The value must be taken before the write | Phase 10 |

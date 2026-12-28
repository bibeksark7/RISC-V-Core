# Waveform notes

How to show one forwarding event and one load-use stall of the in-order core in a waveform viewer.

```sh
source scripts/tool_env.sh
make -C tb/wave                     # writes build/wave/hazards.fst
gtkwave build/wave/hazards.fst      # or: surfer build/wave/hazards.fst
```

The target needs the package `liblz4-dev`, besides the tools listed in the README. It runs the directed
program `sw/directed/hazards.S` with a memory that answers in the next cycle, finds both events in the
signals and prints their time windows. The windows below are from that output. If the program or the
core changes, use the printed ones.

One clock cycle is 10 ns in the file. This is only the scale of the picture and not a clock frequency of
the core. Signals change shortly after a rising edge, which is at 5 ns, 15 ns and so on. The values
in the tables are those just before the rising edge, when the clock is low.

All signals are in the scope `TOP.tb_top.u_core`. Fields of the pipeline registers are in scopes of their
own: `ex_q.pc` is the signal `pc` in the scope `ex_q`, and `ex_q.dec.rs1` is in `ex_q`, `dec`. Show
addresses and data in hexadecimal and register numbers in decimal.

## 1. Forwarding from MEM to EX

**Window: 270 ns to 360 ns. Event at 310 ns.**

```
80000050:  lui   a0, 0xbad1        a0 = 0bad1000
80000054:  addi  a0, a0, -1107     a0 = 0bad0bad, a value that must not be used
80000058:  add   a0, s2, s3        a0 = 80008d90, the value that counts
8000005c:  sub   a1, a0, a2        reads a0
```

At 310 ns three values of `a0` exist. The register file gave the oldest one when `sub` was in ID, WB holds
the second and MEM the newest. The core uses the one from MEM. No cycle is lost.

Signals, in this order: `clk`, `ex_valid_q`, `ex_q.pc`, `ex_q.dec.rs1`, `ex_q.rs1_data`, `mem_valid_q`,
`mem_q.pc`, `mem_q.rd`, `mem_q.result`, `wb_valid_q`, `wb_q.rd`, `wb_value`, `ex_rs1`, `ex_go`.

| Signal | 290 ns | 300 ns | **310 ns** | 320 ns | Meaning |
|---|---|---|---|---|---|
| `ex_q.pc` | 80000054 | 80000058 | **8000005c** | 80000060 | instruction in EX |
| `ex_q.dec.rs1` | 10 | 18 | **10** | 25 | its first source register (`a0` is x10) |
| `ex_q.rs1_data` | 00000000 | 400046c8 | **0bad1000** | 80008d90 | read from the register file in ID |
| `mem_q.rd` | 10 | 10 | **10** | 11 | destination of the instruction in MEM |
| `mem_q.result` | 0bad1000 | 0bad0bad | **80008d90** | 7edd4829 | its result |
| `wb_q.rd` | 0 | 10 | **10** | 10 | destination of the instruction in WB |
| `wb_value` | 00000000 | 0bad1000 | **0bad0bad** | 80008d90 | its result |
| `ex_rs1` | 0bad1000 | 400046c8 | **80008d90** | 80008d90 | operand that EX uses |

At 290 ns there is a second example: `addi` takes `a0` of `lui` from MEM.

## 2. Load-use stall

**Window: 7300 ns to 7390 ns. Event at 7340 ns.**

```
80000630:  lui   a0, 0xbad1
80000634:  addi  a0, a0, -1107     a0 = 0bad0bad, a value that must not be used
80000638:  lw    a0, 0(s4)         a0 = 80008d90
8000063c:  sub   a1, a0, a2        reads a0
```

At 7340 ns `lw` is in EX and only computes its address, so its data cannot reach `sub` in the next cycle.
`sub` waits in ID for one cycle, and EX is empty at 7350 ns. At 7360 ns the data is in WB and goes to EX in
the same cycle.

Signals, in this order: `clk`, `id_valid`, `id_pc`, `id_load_use`, `id_go`, `ex_valid_q`, `ex_q.pc`,
`ex_q.dec.rd`, `o_dmem_req_valid`, `i_dmem_rsp_valid`, `wb_valid_q`, `wb_q.load`, `wb_value`,
`ex_q.rs1_data`, `ex_rs1`.

| Signal | 7330 ns | **7340 ns** | 7350 ns | 7360 ns | Meaning |
|---|---|---|---|---|---|
| `id_pc` | 80000638 | **8000063c** | 8000063c | 80000640 | `sub` is in ID for two cycles |
| `id_load_use` | 0 | **1** | 0 | 0 | the stall |
| `id_go` | 1 | **0** | 1 | 1 | the instruction in ID moves on |
| `ex_valid_q` | 1 | **1** | 0 | 1 | EX is empty for one cycle |
| `ex_q.pc` | 80000634 | **80000638** | (old) | 8000063c | `lw`, nothing, `sub` |
| `o_dmem_req_valid` | 0 | **0** | 1 | 0 | `lw` in MEM sends its request |
| `i_dmem_rsp_valid` | 0 | **0** | 0 | 1 | the data arrives, `lw` is in WB |
| `wb_value` | 80008d90 | **0bad1000** | 0bad0bad | 80008d90 | at 7360 ns the loaded value |
| `ex_rs1` | 0bad1000 | **80008da0** | (unused) | 80008d90 | `sub` uses the loaded value |

At 7330 ns WB is empty (`wb_valid_q` is 0), so `wb_value` means nothing there. At 7360 ns `ex_q.rs1_data`
is 0bad0bad: without the stall and the forwarding from WB, `sub` would use this value.

Branches, multiplies and divides are in this program too. For traps, use
`make -C tb/wave PROGRAM=trap_precision`. The target ends with an error if a program does not have both of the
events above, but the waveform is still written.

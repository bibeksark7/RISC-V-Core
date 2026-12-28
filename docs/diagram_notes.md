# Diagram notes: the in-order core

Every block of the in-order core and every connection between them, as a source for block diagrams.
[spec.md](spec.md) section 7 says how the core behaves; this file says what is wired to what. The top
module is `rtl/inorder/inorder_core.sv`. Names are those of the RTL. Widths are in bits, with the default
parameters.

## 1. Suggested drawings

1. **Overview:** five stages from left to right, the two memory ports, the CSR file under MEM, the
   register file under ID. Only the thick paths: instruction, result, write-back, two redirects, two
   forwarding paths. Sections 2, 3 and 7.
2. **Datapath of EX:** forwarding multiplexers, operand multiplexers, ALU, branch comparison, target adder,
   multiply/divide, result multiplexer. Section 5.3.
3. **Control:** valid bits, ready and go signals, stalls, redirects. Sections 6 to 8.
4. **Fetch unit:** section 5.1.

There is no register between IF and ID. The fetch unit has a two-entry buffer, and ID works on its output
in the same cycle.

## 2. Blocks

| Block (instance) | File | Stage | Contains registers | What it does |
|---|---|---|---|---|
| `u_fetch_unit` | `rtl/inorder/fetch_unit.sv` | IF | PC, response buffer, counters | requests instructions, holds up to 2 for ID, restarts at a redirect |
| `u_pma_check` in `u_fetch_unit` | `rtl/common/pma_check.sv` | IF | no | may this address be executed |
| `u_decoder` | `rtl/common/decoder.sv` | ID | no | instruction word to control signals and immediate |
| `u_regfile` | `rtl/inorder/regfile.sv` | ID (read), WB (write) | 31 x 32 | two read ports, one write port; a value written in this cycle is read in this cycle |
| ID/EX register `ex_q` | `inorder_core.sv` | ID to EX | 249, and `ex_valid_q` | section 4 |
| forwarding multiplexers | `inorder_core.sv` | EX | no | newest value of `rs1` and `rs2` |
| operand multiplexers | `inorder_core.sv` | EX | no | ALU inputs `alu_a`, `alu_b` |
| `u_alu` | `rtl/common/alu.sv` | EX | no | results, load and store addresses, PC + 4 of a jump |
| `u_branch_compare` | `rtl/common/branch_compare.sv` | EX | no | is the branch taken |
| target adder | `inorder_core.sv` | EX | no | branch and jump target |
| `u_muldiv` | `rtl/common/muldiv.sv` | EX | yes | multiply in 4 cycles, divide in 33 |
| `u_pma_check` | `rtl/common/pma_check.sv` | EX | no | may this address be read or written |
| exception and result selection | `inorder_core.sv` | EX | no | builds `mem_d` |
| EX/MEM register `mem_q` | `inorder_core.sv` | EX to MEM | 266, and `mem_valid_q` | section 4 |
| `u_store_align` | `rtl/common/store_align.sv` | MEM | no | store data to its byte lanes, byte strobes |
| `u_csr_file` | `rtl/priv/csr_file.sv` | ID (legal?), MEM (access) | CSRs, counters | CSR reads and writes, trap state, performance counters |
| MEM/WB register `wb_q` | `inorder_core.sv` | MEM to WB | 42, and `wb_valid_q` | section 4 |
| `u_load_align` | `rtl/common/load_align.sv` | WB | no | picks and extends the loaded bytes |
| `u_rvfi_port` | `rtl/inorder/rvfi_port.sv` | MEM and WB | yes | reports each retired instruction; removed in FPGA builds (`RVFI_EN` = 0) |

Two single flags belong to a stage: `md_started_q` in EX (the multiply or divide has been given to
`u_muldiv`) and `mem_requested_q` in MEM (the data request has been accepted).

## 3. Connections to the outside

| Port | Signals (width) | Direction | Connected to |
|---|---|---|---|
| instruction request | `o_imem_req_valid` (1), `o_imem_req_addr` (32) | out | `u_fetch_unit` |
| | `i_imem_req_ready` (1) | in | `u_fetch_unit` |
| instruction response | `i_imem_rsp_valid` (1), `i_imem_rsp_data` (32) | in | `u_fetch_unit` |
| data request | `o_dmem_req_valid` (1), `o_dmem_req_addr` (32), `o_dmem_req_we` (1), `o_dmem_req_size` (2) | out | MEM |
| | `o_dmem_req_wdata` (32), `o_dmem_req_wstrb` (4) | out | `u_store_align` in MEM |
| | `i_dmem_req_ready` (1) | in | MEM |
| data response | `i_dmem_rsp_valid` (1), `i_dmem_rsp_rdata` (32) | in | WB; `i_dmem_rsp_rdata` goes to `u_load_align` |
| retirement trace | `o_rvfi_*` | out | `u_rvfi_port` |
| `clk`, `rst` | 1 each | in | every block with registers |

Inputs that this core does not use: `i_imem_rsp_err`, `i_dmem_rsp_err` and the four interrupt lines
`i_irq_m_soft`, `i_irq_m_timer`, `i_irq_m_ext`, `i_irq_s_ext`.

## 4. Pipeline registers

| Register | Fields (width) | Loaded when |
|---|---|---|
| ID/EX `ex_q` | `pc` (32), `insn` (32), `dec` (84, the decoded instruction), `rs1_data` (32), `rs2_data` (32), `exc` (1), `cause` (4), `tval` (32) | `id_go` |
| EX/MEM `mem_q` | `pc` (32), `next_pc` (32), `insn` (32), `cls` (4), `rs1` (5), `rs2` (5), `rd` (5), `rs1_data` (32), `rs2_data` (32, also the store data), `result` (32), `mem_size` (2), `mem_unsigned` (1), `csr_op` (2), `csr_write` (1), `csr_addr` (12), `exc` (1), `cause` (4), `tval` (32) | `ex_go` |
| MEM/WB `wb_q` | `load` (1), `store` (1), `rd` (5), `result` (32), `mem_size` (2), `mem_unsigned` (1) | `mem_go` |

- `result` in `mem_q` is the register value, the memory address or the operand of a CSR instruction. In
  `wb_q` it is the register value, or the address of a load.
- While an instruction waits in EX, `rs1_data` and `rs2_data` of `ex_q` are written again with the forwarded
  value once it is there. In a drawing this is a path from the forwarding multiplexers back to `ex_q`.
- An instruction with an exception goes on with `exc` = 1 and `rd` = 0, so it writes no register.

Fields of `dec`: `cls` (4), `alu_op` (4), `alu_a` (2), `alu_b` (2), `branch_op` (3), `muldiv_op` (3),
`mem_size` (2), `mem_unsigned` (1), `csr_op` (2), `csr_use_imm` (1), `csr_write` (1), `csr_addr` (12),
`rs1` (5), `rs2` (5), `rd` (5), `imm` (32).

## 5. Connections inside the core

### 5.1 IF and ID

| From | To | Signal (width) |
|---|---|---|
| `u_fetch_unit` | ID | `id_valid` (1), `id_pc` (32), `id_word` (32), `id_fault` (1) |
| ID | `u_fetch_unit` | `id_ready` (1) |
| EX, MEM | `u_fetch_unit` | redirect: `ex_redirect \|\| mem_redirect` (1), and `mem_target` or `ex_target` (32) |
| `u_fetch_unit` | `u_decoder` | `id_word` (32) |
| `u_decoder` | ID/EX, hazard check | `id_dec` (84); `id_insn` (32), the word as it is reported |
| `u_decoder` | `u_regfile` | `id_dec.rs1` (5), `id_dec.rs2` (5) |
| `u_regfile` | ID/EX | `id_rs1_data` (32), `id_rs2_data` (32) |
| `u_decoder` | `u_csr_file` | `id_dec.csr_addr` (12), `id_dec.csr_write` (1) |
| `u_csr_file` | ID | `id_csr_legal` (1) |
| `ex_q.dec` | ID, load-use check | `cls`, `rd` of the instruction in EX |

Inside the fetch unit: the PC `pc_q` goes to the region check and to the request address. The next PC is
`pc_q + 4`, the redirect target, or `target_q`, a target that was kept because an old request still
waited. A response goes to ID directly when the buffer is empty, otherwise into the buffer `buf_q` (2
entries with PC, word and fault flag). `inflight_q` counts the open requests and `stale_q` the responses
that must be dropped after a redirect. A request is only made when a buffer entry is free for its answer.

### 5.2 Exceptions found in ID

A multiplexer sets `exc`, `cause` and `tval` of the ID/EX register, first match first: fetch fault, illegal
instruction or CSR access, ECALL, EBREAK.

### 5.3 EX

| From | To | Signal (width) |
|---|---|---|
| ID/EX, MEM, WB | forwarding multiplexers | `ex_q.rs1_data`, `ex_q.rs2_data`; `mem_q.result`; `wb_value` (32 each) |
| forwarding multiplexers | operand multiplexers, `u_branch_compare`, `u_muldiv`, target adder (`rs1`), EX/MEM | `ex_rs1`, `ex_rs2` (32 each) |
| operand multiplexers | `u_alu` | `alu_a` = `ex_rs1`, PC or 0; `alu_b` = `ex_rs2`, immediate or 4 |
| `u_alu` | result multiplexer, `u_pma_check`, alignment check | `alu_result` (32) |
| `u_branch_compare` | `ex_taken` | `branch_true` (1) |
| target adder | redirect, EX/MEM (`next_pc`, `tval`) | `ex_target` (32) = PC or `ex_rs1`, plus the immediate, with bit 0 cleared |
| EX | `u_muldiv` | `md_start` (1), `ex_q.dec.muldiv_op` (3), `ex_rs1`, `ex_rs2` |
| `u_muldiv` | EX | `md_ready` (1), `md_valid` (1), `md_result` (32) |
| MEM | `u_muldiv` | `mem_redirect` (1) as flush, `mem_ready` (1) as "the result is taken" |
| `u_pma_check` | exception selection | `ex_attr` (4); bit 0 read, bit 1 write |
| result multiplexer | EX/MEM `result` | `md_result`; the CSR operand (immediate or `ex_rs1`); otherwise `alu_result` |

Exceptions found here: misaligned target of a taken branch or jump, misaligned load or store, access fault.
They set `exc`, `cause` and `tval` of the EX/MEM register.

### 5.4 MEM

| From | To | Signal (width) |
|---|---|---|
| EX/MEM | data port | `mem_q.result` (32) as address, `mem_q.mem_size` (2) |
| EX/MEM | `u_store_align` | `mem_q.result[1:0]`, `mem_q.mem_size`, `mem_q.rs2_data` |
| EX/MEM | `u_csr_file` | CSR access: `mem_csr` (1), `csr_op` (2), `csr_write` (1), `csr_addr` (12), `result` (32) |
| EX/MEM | `u_csr_file` | trap: `mem_trap` (1), `pc` (32), `cause` (4, extended to 32), `tval` (32); `mem_mret` (1) |
| `u_csr_file` | MEM/WB | `csr_rdata` (32), the register value of a CSR instruction |
| `u_csr_file` | redirect target | `trap_target` (32, from `mtvec`), `mepc` (32) |
| pipeline control | `u_csr_file` | retire (1), `events` (6) for the counters |
| EX/MEM | MEM/WB | `result` (32), `rd` (5), kind and size of the memory access |

### 5.5 WB

| From | To | Signal (width) |
|---|---|---|
| data port | `u_load_align` | `i_dmem_rsp_rdata` (32) |
| MEM/WB | `u_load_align` | `wb_q.result[1:0]`, `mem_size`, `mem_unsigned` |
| `u_load_align` or MEM/WB | `wb_value` (32) | `load_value` for a load, otherwise `wb_q.result` |
| WB | `u_regfile` | `wb_go` (1), `wb_q.rd` (5), `wb_value` (32) |
| WB | forwarding multiplexers in EX | `wb_q.rd` (5), `wb_value` (32) |

### 5.6 Retirement trace

`u_rvfi_port` takes the record of an instruction when it leaves MEM (`mem_go`): PC, next PC, word, registers,
operands, memory address and size, CSR access, and the CSR values before and after it (`csr_state`,
`csr_state_next`). It adds `wb_value` and the memory word when the instruction leaves WB (`wb_go`) and then
drives `o_rvfi_*`. It drives nothing inside the core.

## 6. How instructions move

| Stage | Holds an instruction | It leaves when | The stage can take the next one when |
|---|---|---|---|
| ID | `id_valid` | `id_go` = `id_valid && id_ready` | (the fetch buffer) |
| EX | `ex_valid_q` | `ex_go`: MEM is ready, both operands are there, a multiply or divide has its result, and MEM does not redirect | `ex_ready` = empty or `ex_go` |
| MEM | `mem_valid_q` | `mem_go`: WB is ready, and a load or store has had its request accepted | `mem_ready` = empty or `mem_go` |
| WB | `wb_valid_q` | `wb_go`: always, but a load or store waits for its response | `wb_ready` = empty or `wb_go` |

`id_ready` = `ex_ready` and no load-use stall. The ready signals run from right to left within one cycle: WB to
MEM to EX to ID to the fetch unit.

## 7. Forwarding paths

| Path | Value | Condition, for each of `rs1` and `rs2` |
|---|---|---|
| MEM to EX | `mem_q.result` | `mem_valid_q`, same register, not x0. First choice |
| WB to EX | `wb_value` | `wb_valid_q`, same register, not x0. Second choice |
| WB to ID | `wb_value` | inside `u_regfile`: a register that is read while it is written |
| none | `ex_q.rs1_data`, `ex_q.rs2_data` | neither of the first two |

If the chosen instruction is a load whose data is not there yet, the operand is not ready and EX waits. A
load in MEM never has its data. The result of a CSR instruction is not forwarded: the instructions behind it
are dropped and fetched again.

## 8. Stalls and redirects

| Stall | Where the instruction waits | Signal |
|---|---|---|
| no instruction from memory | ID is empty | `!id_valid` |
| load-use | ID, one cycle | `id_load_use` |
| multiply or divide running | EX | `ex_muldiv && !md_valid` |
| data of a load not there | EX (user of the data) and WB (the load) | `!ex_rs1_ready`, `!ex_rs2_ready`, `!wb_go` |
| data request not accepted | MEM | `mem_access && !mem_accepted` |

| Redirect | From | Target | Dropped |
|---|---|---|---|
| taken branch, JAL, JALR | EX, `ex_redirect` | `ex_target` | what the fetch unit holds, so also the instruction in ID |
| trap | MEM, `mem_redirect` | `trap_target` (`mtvec`) | fetch unit, ID, EX |
| MRET | MEM, `mem_redirect` | `mepc` | fetch unit, ID, EX |
| CSR instruction, FENCE.I | MEM, `mem_redirect` | `mem_q.pc + 4` | fetch unit, ID, EX |

Both never happen in the same cycle, because an instruction does not leave EX while MEM redirects. The
multiplexer in front of the fetch unit still puts MEM first.

## 9. Easy to draw wrong

- The data request leaves from MEM and its response arrives in WB. Two requests can be open: one of the
  instruction in WB and one of that in MEM.
- The register file is written from WB, but it is drawn in ID.
- `u_csr_file` is used twice: ID asks whether an access is legal, MEM does it.
- The branch target has its own adder. The ALU computes PC + 4 for the register of a jump at the same time.
- Stores need `rs2` twice in the drawing: through forwarding in EX, then as `mem_q.rs2_data` to
  `u_store_align`.

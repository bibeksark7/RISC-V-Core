// Functional coverage that is visible on the RVFI port (verification plan section
// 4: instructions, operands, control flow, traps and memory). It does not
// depend on the core, so the same bins apply to every core version.
//
// scripts/coverage.py counts the same bins again from the RVFI trace, with code of
// its own, and requires the same numbers.
//
// A packet that did not retire counts only where a bin is about a trap. All decisions
// come from the instruction word, the register values and the next PC of the packet.
`define BINS_ALU_RR \
    bins add = {I_ADD}; bins sub = {I_SUB}; bins sll = {I_SLL}; bins slt = {I_SLT}; \
    bins sltu = {I_SLTU}; bins xor_ = {I_XOR}; bins srl = {I_SRL}; bins sra = {I_SRA}; \
    bins or_ = {I_OR}; bins and_ = {I_AND};
`define BINS_MULDIV \
    bins mul = {I_MUL}; bins mulh = {I_MULH}; bins mulhsu = {I_MULHSU}; bins mulhu = {I_MULHU}; \
    bins div = {I_DIV}; bins divu = {I_DIVU}; bins rem = {I_REM}; bins remu = {I_REMU};
`define BINS_ALU_RI \
    bins addi = {I_ADDI}; bins slti = {I_SLTI}; bins sltiu = {I_SLTIU}; bins xori = {I_XORI}; \
    bins ori = {I_ORI}; bins andi = {I_ANDI}; bins slli = {I_SLLI}; bins srli = {I_SRLI}; \
    bins srai = {I_SRAI};
`define BINS_LOAD \
    bins lb = {I_LB}; bins lbu = {I_LBU}; bins lh = {I_LH}; bins lhu = {I_LHU}; bins lw = {I_LW};
`define BINS_STORE \
    bins sb = {I_SB}; bins sh = {I_SH}; bins sw = {I_SW};
`define BINS_BRANCH \
    bins beq = {I_BEQ}; bins bne = {I_BNE}; bins blt = {I_BLT}; bins bge = {I_BGE}; \
    bins bltu = {I_BLTU}; bins bgeu = {I_BGEU};
`define BINS_CSR_REG \
    bins csrrw = {I_CSRRW}; bins csrrs = {I_CSRRS}; bins csrrc = {I_CSRRC};
`define BINS_CSR_IMM \
    bins csrrwi = {I_CSRRWI}; bins csrrsi = {I_CSRRSI}; bins csrrci = {I_CSRRCI};
`define BINS_CORNER \
    bins zero = {C_ZERO}; bins minus_one = {C_MINUS_ONE}; bins min = {C_MIN}; bins max = {C_MAX};

module rvfi_cov
    import cov_pkg::*;
#(
    parameter int          NRET      = 1,
    parameter logic [31:0] RAM_BASE  = 32'h8000_0000,
    parameter logic [31:0] RAM_BYTES = 32'h0100_0000
) (
    input logic               clk,
    input logic               rst,
    input logic [NRET-1:0]    rvfi_valid,
    input logic [32*NRET-1:0] rvfi_insn,
    input logic [NRET-1:0]    rvfi_trap,
    input logic [32*NRET-1:0] rvfi_rs1_rdata,
    input logic [32*NRET-1:0] rvfi_rs2_rdata,
    input logic [32*NRET-1:0] rvfi_rd_wdata,
    input logic [32*NRET-1:0] rvfi_pc_rdata,
    input logic [32*NRET-1:0] rvfi_pc_wdata,
    input logic [32*NRET-1:0] rvfi_csr_mcause_wdata
);

    localparam logic [31:0] RAM_LAST = RAM_BASE + RAM_BYTES - 32'd1;

    typedef enum logic [2:0] {C_ZERO, C_MINUS_ONE, C_MIN, C_MAX, C_OTHER} corner_e;
    typedef enum logic [2:0] {EDGE_FIRST, EDGE_LAST, EDGE_BELOW, EDGE_ABOVE, EDGE_NONE} edge_e;
    typedef enum logic [2:0] {
        ILL_LOW_00, ILL_LOW_01, ILL_LOW_10, ILL_LONG, ILL_CSR, ILL_SYSTEM, ILL_OTHER, ILL_NONE
    } illegal_e;
    typedef enum logic [2:0] {
        OVERLAP_EXACT, OVERLAP_INSIDE, OVERLAP_PARTIAL, OVERLAP_SAME_WORD, OVERLAP_NONE
    } overlap_e;
    typedef enum logic [2:0] {
        READ64_MCYCLE_ONCE, READ64_MCYCLE_REPEATED, READ64_MINSTRET_ONCE, READ64_MINSTRET_REPEATED,
        READ64_NONE
    } read64_e;

    // ---------------------------------------------------------- covergroups

    // A coverpoint named x_* is only an axis of a cross and has no goal of its own.

    // The instruction, or I_NONE if it trapped. ECALL and EBREAK always trap and count
    // when they do.
    covergroup cg_insn with function sample (insn_e insn);
        retired: coverpoint insn {
            `BINS_ALU_RR `BINS_MULDIV `BINS_ALU_RI `BINS_LOAD `BINS_STORE `BINS_BRANCH
            `BINS_CSR_REG `BINS_CSR_IMM
            bins jalr = {I_JALR}; bins jal = {I_JAL}; bins lui = {I_LUI}; bins auipc = {I_AUIPC};
            bins fence = {I_FENCE}; bins fence_i = {I_FENCE_I}; bins ecall = {I_ECALL};
            bins ebreak = {I_EBREAK}; bins mret = {I_MRET}; bins wfi = {I_WFI};
        }
    endgroup

    // Retired instructions only. The last three arguments are the instruction where the
    // property holds, and I_NONE otherwise.
    covergroup cg_operand with function sample (
        insn_e insn, corner_e a, corner_e b, insn_e if_rd_x0, insn_e if_same, insn_e if_rd_rs1);
        x_op_rr: coverpoint insn { option.weight = 0; `BINS_ALU_RR `BINS_MULDIV }
        x_op_ri: coverpoint insn { option.weight = 0; `BINS_ALU_RI }
        x_rs1: coverpoint a { option.weight = 0; `BINS_CORNER }
        x_rs2: coverpoint b { option.weight = 0; `BINS_CORNER }
        corner_rr: cross x_op_rr, x_rs1, x_rs2;
        corner_ri: cross x_op_ri, x_rs1;
        rd_x0: coverpoint if_rd_x0 {
            `BINS_ALU_RR `BINS_MULDIV `BINS_ALU_RI `BINS_LOAD `BINS_CSR_REG `BINS_CSR_IMM
            bins jalr = {I_JALR}; bins jal = {I_JAL}; bins lui = {I_LUI}; bins auipc = {I_AUIPC};
        }
        rs1_is_rs2: coverpoint if_same { `BINS_ALU_RR `BINS_MULDIV `BINS_STORE `BINS_BRANCH }
        rd_is_rs1: coverpoint if_rd_rs1 {
            `BINS_ALU_RR `BINS_MULDIV `BINS_ALU_RI `BINS_LOAD `BINS_CSR_REG
            bins jalr = {I_JALR};
        }
    endgroup

    // CSR instructions. absent: a CSR that spec section 4 does not list.
    covergroup cg_csr with function sample (
        insn_e insn, logic [11:0] addr, logic retired, logic writes, logic listed);
        x_form: coverpoint insn { option.weight = 0; `BINS_CSR_REG `BINS_CSR_IMM }
        x_csr: coverpoint addr iff (retired) {
            option.weight = 0;
            bins mstatus = {12'h300}; bins misa = {12'h301}; bins mie = {12'h304};
            bins mtvec = {12'h305}; bins mstatush = {12'h310}; bins mcountinhibit = {12'h320};
            bins mhpmevent[] = {[12'h323:12'h33F]};
            bins mscratch = {12'h340}; bins mepc = {12'h341}; bins mcause = {12'h342};
            bins mtval = {12'h343}; bins mip = {12'h344};
            bins tselect = {12'h7A0}; bins tdata1 = {12'h7A1}; bins tdata2 = {12'h7A2};
            bins tdata3 = {12'h7A3}; bins tinfo = {12'h7A4}; bins mcontext = {12'h7A8};
            bins mcycle = {12'hB00}; bins minstret = {12'hB02};
            bins mhpmcounter[] = {[12'hB03:12'hB1F]};
            bins mcycleh = {12'hB80}; bins minstreth = {12'hB82};
            bins mhpmcounterh[] = {[12'hB83:12'hB9F]};
            bins mvendorid = {12'hF11}; bins marchid = {12'hF12}; bins mimpid = {12'hF13};
            bins mhartid = {12'hF14}; bins mconfigptr = {12'hF15};
        }
        x_read_only: coverpoint addr iff (!retired && writes) {
            option.weight = 0;
            bins mvendorid = {12'hF11}; bins marchid = {12'hF12}; bins mimpid = {12'hF13};
            bins mhartid = {12'hF14}; bins mconfigptr = {12'hF15};
        }
        access: cross x_form, x_csr;
        write_traps: cross x_form, x_read_only;
        absent: coverpoint writes iff (!retired && !listed) { bins read = {0}; bins write = {1}; }
    endgroup

    covergroup cg_control with function sample (
        insn_e insn, logic trapped, logic taken, logic backward, logic misaligned, logic odd);
        x_branch_op: coverpoint insn { option.weight = 0; `BINS_BRANCH }
        x_outcome: coverpoint taken iff (!trapped) {
            option.weight = 0; bins not_taken = {0}; bins taken = {1};
        }
        x_direction: coverpoint backward { option.weight = 0; bins forward = {0}; bins backward = {1}; }
        branch: cross x_branch_op, x_outcome, x_direction;
        jal: coverpoint backward iff (insn == I_JAL && !trapped) {
            bins forward = {0}; bins backward = {1};
        }
        // The sum of JALR before bit 0 is cleared.
        jalr: coverpoint odd iff (insn == I_JALR && !trapped) { bins even_sum = {0}; bins odd_sum = {1}; }
        // The target is not a multiple of 4.
        misaligned_traps: coverpoint insn iff (trapped && misaligned && taken) {
            `BINS_BRANCH bins jal = {I_JAL}; bins jalr = {I_JALR};
        }
        misaligned_not_taken: coverpoint insn iff (misaligned && !taken) { `BINS_BRANCH }
    endgroup

    // insn is the instruction of a load or store that trapped, and I_NONE otherwise.
    covergroup cg_trap with function sample (
        logic [31:0] cause_value, insn_e insn, logic misaligned, logic outside, illegal_e illegal_kind);
        cause: coverpoint cause_value {
            bins insn_misaligned = {0}; bins insn_fault = {1}; bins illegal_insn = {2};
            bins breakpoint = {3}; bins load_misaligned = {4}; bins load_fault = {5};
            bins store_misaligned = {6}; bins store_fault = {7}; bins ecall_m = {11};
        }
        misaligned_access: coverpoint insn iff (misaligned) {
            bins lh = {I_LH}; bins lhu = {I_LHU}; bins lw = {I_LW}; bins sh = {I_SH}; bins sw = {I_SW};
        }
        access_fault: coverpoint insn iff (outside && !misaligned) { `BINS_LOAD `BINS_STORE }
        misaligned_and_outside: coverpoint insn iff (outside && misaligned) {
            bins lh = {I_LH}; bins lhu = {I_LHU}; bins lw = {I_LW}; bins sh = {I_SH}; bins sw = {I_SW};
        }
        illegal: coverpoint illegal_kind {
            bins low_00 = {ILL_LOW_00}; bins low_01 = {ILL_LOW_01}; bins low_10 = {ILL_LOW_10};
            bins long_prefix = {ILL_LONG}; bins csr = {ILL_CSR}; bins system = {ILL_SYSTEM};
            bins other = {ILL_OTHER};
        }
    endgroup

    // Loads and stores, also those that trap. offset: accesses in RAM.
    covergroup cg_memory with function sample (
        insn_e insn, logic [1:0] low_bits, logic inside_ram, edge_e at_edge, overlap_e overlap);
        x_op: coverpoint insn { option.weight = 0; `BINS_LOAD `BINS_STORE }
        x_low: coverpoint low_bits iff (inside_ram) {
            option.weight = 0; bins at_0 = {0}; bins at_1 = {1}; bins at_2 = {2}; bins at_3 = {3};
        }
        x_ram_edge: coverpoint at_edge {
            option.weight = 0;
            bins first = {EDGE_FIRST}; bins last = {EDGE_LAST};
            bins below_ram = {EDGE_BELOW}; bins above_ram = {EDGE_ABOVE};
        }
        offset: cross x_op, x_low;
        boundary: cross x_op, x_ram_edge;
        // A load right behind a store to the same word.
        after_store: coverpoint overlap {
            bins exact = {OVERLAP_EXACT}; bins inside_ = {OVERLAP_INSIDE};
            bins partial = {OVERLAP_PARTIAL}; bins same_word = {OVERLAP_SAME_WORD};
        }
    endgroup

    covergroup cg_fetch with function sample (edge_e at_edge);
        boundary: coverpoint at_edge {
            bins first = {EDGE_FIRST}; bins last = {EDGE_LAST};
            bins below_ram = {EDGE_BELOW}; bins above_ram = {EDGE_ABOVE};
        }
    endgroup

    // The high-low-high loop for a 64-bit counter: the high half was the same, or it
    // changed and the loop repeats.
    covergroup cg_counter with function sample (read64_e kind);
        read_64: coverpoint kind {
            bins mcycle_once = {READ64_MCYCLE_ONCE};
            bins mcycle_repeated = {READ64_MCYCLE_REPEATED};
            bins minstret_once = {READ64_MINSTRET_ONCE};
            bins minstret_repeated = {READ64_MINSTRET_REPEATED};
        }
    endgroup

    cg_insn    u_insn    = new;
    cg_operand u_operand = new;
    cg_csr     u_csr     = new;
    cg_control u_control = new;
    cg_trap    u_trap    = new;
    cg_memory  u_memory  = new;
    cg_fetch   u_fetch   = new;
    cg_counter u_counter = new;

    // ------------------------------------------------------------- packets

    function automatic corner_e corner(logic [31:0] value);
        unique case (value)
            32'h0000_0000: return C_ZERO;
            32'hFFFF_FFFF: return C_MINUS_ONE;
            32'h8000_0000: return C_MIN;
            32'h7FFF_FFFF: return C_MAX;
            default:       return C_OTHER;
        endcase
    endfunction

    function automatic logic listed_csr(logic [11:0] addr);
        return addr inside {12'h300, 12'h301, 12'h304, 12'h305, 12'h310, 12'h320, [12'h323:12'h344],
            [12'h7A0:12'h7A4], 12'h7A8, 12'hB00, [12'hB02:12'hB1F], 12'hB80, [12'hB82:12'hB9F],
            [12'hF11:12'hF15]};
    endfunction

    /* verilator lint_off UNUSEDSIGNAL */  // the other bits do not matter here
    function automatic illegal_e illegal_kind(logic [31:0] insn);
    /* verilator lint_on UNUSEDSIGNAL */
        if (insn[1:0] == 2'b00) return ILL_LOW_00;
        if (insn[1:0] == 2'b01) return ILL_LOW_01;
        if (insn[1:0] == 2'b10) return ILL_LOW_10;
        if (insn[4:0] == 5'b11111) return ILL_LONG;
        if (insn[6:0] == 7'b1110011) return insn[13:12] != 2'b00 ? ILL_CSR : ILL_SYSTEM;
        return ILL_OTHER;
    endfunction

    // Where [addr, addr + size) lies at an end of RAM.
    function automatic edge_e ram_edge(logic [31:0] addr, logic [31:0] size);
        if (addr == RAM_BASE) return EDGE_FIRST;
        if (addr + size - 32'd1 == RAM_LAST) return EDGE_LAST;
        if (addr + size == RAM_BASE) return EDGE_BELOW;
        if (addr == RAM_LAST + 32'd1) return EDGE_ABOVE;
        return EDGE_NONE;
    endfunction

    // What the packets before this one were, for the sequences.
    typedef struct packed {
        logic        read;       // reads a CSR and writes none
        logic [11:0] csr;
        logic [31:0] value;
        logic [31:0] pc;
    } csr_read_t;

    csr_read_t [2:0] reads;      // of the last three packets, the last one in entry 0
    logic            store_valid;  // the last packet is a store that retired
    logic [31:0]     store_addr, store_size;

    // One packet, in program order.
    task automatic packet(
        logic [31:0] insn, logic trapped, logic [31:0] rs1, logic [31:0] rs2, logic [31:0] rd_value,
        logic [31:0] pc, logic [31:0] next_pc, logic [31:0] cause);
        insn_e       kind = decode(insn);
        logic        is_load = kind inside {[I_LB:I_LW]};
        logic        is_store = kind inside {[I_SB:I_SW]};
        logic        is_branch = kind inside {[I_BEQ:I_BGEU]};
        logic        is_csr = kind inside {[I_CSRRW:I_CSRRCI]};
        logic        has_rd = kind inside {[I_ADD:I_JAL]};
        logic        rd_x0 = insn[11:7] == 5'd0;
        logic        writes = kind inside {I_CSRRW, I_CSRRWI} || insn[19:15] != 5'd0;
        logic [31:0] i_imm = 32'(signed'(insn[31:20]));
        logic [31:0] s_imm = 32'(signed'({insn[31:25], insn[11:7]}));
        logic [31:0] b_imm = 32'(signed'({insn[31], insn[7], insn[30:25], insn[11:8], 1'b0}));
        logic [31:0] j_imm = 32'(signed'({insn[31], insn[19:12], insn[20], insn[30:21], 1'b0}));
        logic [31:0] addr = rs1 + (is_store ? s_imm : i_imm);
        /* verilator lint_off UNUSEDSIGNAL */
        logic [31:0] target;  // only its two low bits matter
        /* verilator lint_on UNUSEDSIGNAL */
        logic [31:0] size;
        logic        taken, misaligned, inside_ram;
        overlap_e    overlap = OVERLAP_NONE;

        // ---- instruction and operands
        u_insn.sample(trapped && !(kind inside {I_ECALL, I_EBREAK}) ? I_NONE : kind);
        if (!trapped && kind inside {[I_ADD:I_BGEU]}) begin
            u_operand.sample(kind, corner(rs1), corner(rs2), has_rd && rd_x0 ? kind : I_NONE,
                insn[19:15] == insn[24:20] ? kind : I_NONE,
                has_rd && !rd_x0 && insn[11:7] == insn[19:15] ? kind : I_NONE);
        end
        if (is_csr) u_csr.sample(kind, insn[31:20], !trapped, writes, listed_csr(insn[31:20]));

        // ---- branches and jumps
        unique case (kind)
            I_BEQ:   taken = rs1 == rs2;
            I_BNE:   taken = rs1 != rs2;
            I_BLT:   taken = signed'(rs1) < signed'(rs2);
            I_BGE:   taken = signed'(rs1) >= signed'(rs2);
            I_BLTU:  taken = rs1 < rs2;
            I_BGEU:  taken = rs1 >= rs2;
            default: taken = 1'b1;
        endcase
        target = kind == I_JALR ? addr : pc + (kind == I_JAL ? j_imm : b_imm);
        if (is_branch || kind inside {I_JAL, I_JALR}) begin
            u_control.sample(kind, trapped, taken, kind == I_JAL ? insn[31] : is_branch && insn[31],
                target[1], target[0]);
        end

        // ---- memory
        size       = 32'd1 << insn[13:12];
        misaligned = (addr & (size - 32'd1)) != '0;
        inside_ram = addr >= RAM_BASE && addr + size - 32'd1 <= RAM_LAST && addr + size - 32'd1 >= addr;
        if (is_load && !trapped && store_valid && addr[31:2] == store_addr[31:2]) begin
            if (addr == store_addr && size == store_size) overlap = OVERLAP_EXACT;
            else if (addr >= store_addr && addr + size <= store_addr + store_size) overlap = OVERLAP_INSIDE;
            else if (addr < store_addr + store_size && store_addr < addr + size) overlap = OVERLAP_PARTIAL;
            else overlap = OVERLAP_SAME_WORD;
        end
        if (is_load || is_store) begin
            u_memory.sample(kind, addr[1:0], inside_ram, misaligned ? EDGE_NONE : ram_edge(addr, size),
                overlap);
        end
        u_fetch.sample(ram_edge(pc, 32'd4));
        store_valid = is_store && !trapped;
        store_addr  = addr;
        store_size  = size;

        // ---- traps
        if (trapped) begin
            u_trap.sample(cause, is_load || is_store ? kind : I_NONE, misaligned, !inside_ram,
                cause == 32'd2 ? illegal_kind(insn) : ILL_NONE);
        end

        // ---- the loop that reads a 64-bit counter: three reads and a BNE of the
        //      two high halves, back to the first read
        if (kind == I_BNE && reads[0].read && reads[1].read && reads[2].read && pc + b_imm == reads[2].pc &&
            pc == reads[2].pc + 32'd12 && reads[2].csr == reads[0].csr &&
            reads[1].csr == {reads[0].csr & 12'hF7F} && reads[0].csr inside {12'hB80, 12'hB82}) begin
            logic is_mcycle = reads[0].csr == 12'hB80;
            if (reads[2].value == reads[0].value && next_pc == pc + 32'd4) begin
                u_counter.sample(is_mcycle ? READ64_MCYCLE_ONCE : READ64_MINSTRET_ONCE);
            end else if (reads[2].value != reads[0].value && next_pc == reads[2].pc) begin
                u_counter.sample(is_mcycle ? READ64_MCYCLE_REPEATED : READ64_MINSTRET_REPEATED);
            end
        end
        reads = {reads[1:0], csr_read_t'{is_csr && !trapped && !writes, insn[31:20], rd_value, pc}};
    endtask

    // The packets of one cycle are taken one after the other, so blocking assignments.
    /* verilator lint_off BLKSEQ */
    always @(posedge clk) begin
        if (rst) begin
            reads       = '0;
            store_valid = 1'b0;
            store_addr  = '0;
            store_size  = '0;
        end else begin
            for (int c = 0; c < NRET; c++) begin
                if (rvfi_valid[c]) begin
                    packet(rvfi_insn[32*c+:32], rvfi_trap[c], rvfi_rs1_rdata[32*c+:32],
                        rvfi_rs2_rdata[32*c+:32], rvfi_rd_wdata[32*c+:32], rvfi_pc_rdata[32*c+:32],
                        rvfi_pc_wdata[32*c+:32], rvfi_csr_mcause_wdata[32*c+:32]);
                end
            end
        end
    end
    /* verilator lint_on BLKSEQ */

endmodule

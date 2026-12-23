// In-order RV32IM core with five stages (spec section 7).
//
//   IF   fetch_unit: PC, PMA check, instruction port, response buffer
//   ID   takes the instruction from the fetch unit, decodes it, reads the
//        registers and finds illegal instructions. It has no register in front
//        of it: the fetch unit's buffer holds the instruction while ID waits.
//   EX   ALU, branches and jumps, load and store addresses with their alignment
//        and PMA checks, multiply/divide
//   MEM  commit point: traps, MRET, CSR access, FENCE.I, data port request
//   WB   data port response, register write, RVFI packet
//
// Movement. Each stage holds one instruction, marked by a valid bit, and passes
// it on in the cycle in which <stage>_go is 1. It can go when it has finished
// and the next stage is empty or goes in the same cycle. Everything an
// instruction changes outside its stage happens in the cycle in which it goes,
// so waiting never repeats or loses an effect. The one exception is the data
// request, which leaves as early as possible; mem_requested_q records that it
// was accepted.
//
// Redirects. A taken branch or jump redirects fetch when it leaves EX. A trap,
// MRET, FENCE.I or CSR instruction restarts fetch when it leaves MEM; the
// younger instructions in EX and ID are dropped, and this redirect wins over one
// from EX. Neither has an effect outside the core yet.
//
// Ports: spec section 3.2, protocol in section 3.3. The interrupt lines are
// not used before Milestone 4, and the bus error inputs not before Milestone 3
// (spec section 2). NRET and FETCH_WIDTH must be 1 in this core. RVFI_EN = 0
// ties the RVFI port to zero.
module inorder_core
    import core_pkg::*;
#(
    parameter logic [31:0]                  RESET_PC             = 32'h8000_0000,
    parameter int                           FETCH_WIDTH          = 1,
    parameter int                           NRET                 = 1,
    parameter int                           RVFI_EN              = 1,
    parameter int                           NUM_HPM              = 6,
    parameter int                           PMA_REGIONS          = 1,
    parameter logic [PMA_REGIONS-1:0][31:0] PMA_BASE             = 32'h8000_0000,
    parameter logic [PMA_REGIONS-1:0][31:0] PMA_SIZE             = 32'h0100_0000,
    parameter logic [PMA_REGIONS-1:0][3:0]  PMA_ATTR             = 4'b0111,
    parameter int                           IMEM_MAX_OUTSTANDING = 2,
    parameter int                           DMEM_MAX_OUTSTANDING = 2
) (
    input  logic                      clk,
    input  logic                      rst,

    output logic                      o_imem_req_valid,
    input  logic                      i_imem_req_ready,
    output logic [31:0]               o_imem_req_addr,
    input  logic                      i_imem_rsp_valid,
    input  logic [32*FETCH_WIDTH-1:0] i_imem_rsp_data,

    output logic                      o_dmem_req_valid,
    input  logic                      i_dmem_req_ready,
    output logic [31:0]               o_dmem_req_addr,
    output logic                      o_dmem_req_we,
    output logic [1:0]                o_dmem_req_size,
    output logic [31:0]               o_dmem_req_wdata,
    output logic [3:0]                o_dmem_req_wstrb,
    input  logic                      i_dmem_rsp_valid,
    input  logic [31:0]               i_dmem_rsp_rdata,

    // Not used by this core (see above).
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic                      i_imem_rsp_err,
    input  logic                      i_dmem_rsp_err,
    input  logic                      i_irq_m_soft,
    input  logic                      i_irq_m_timer,
    input  logic                      i_irq_m_ext,
    input  logic                      i_irq_s_ext,
    /* verilator lint_on UNUSEDSIGNAL */

    output logic [NRET-1:0]     o_rvfi_valid,
    output logic [64*NRET-1:0]  o_rvfi_order,
    output logic [32*NRET-1:0]  o_rvfi_insn,
    output logic [NRET-1:0]     o_rvfi_trap,
    output logic [NRET-1:0]     o_rvfi_halt,
    output logic [NRET-1:0]     o_rvfi_intr,
    output logic [2*NRET-1:0]   o_rvfi_mode,
    output logic [2*NRET-1:0]   o_rvfi_ixl,
    output logic [5*NRET-1:0]   o_rvfi_rs1_addr,
    output logic [5*NRET-1:0]   o_rvfi_rs2_addr,
    output logic [32*NRET-1:0]  o_rvfi_rs1_rdata,
    output logic [32*NRET-1:0]  o_rvfi_rs2_rdata,
    output logic [5*NRET-1:0]   o_rvfi_rd_addr,
    output logic [32*NRET-1:0]  o_rvfi_rd_wdata,
    output logic [32*NRET-1:0]  o_rvfi_pc_rdata,
    output logic [32*NRET-1:0]  o_rvfi_pc_wdata,
    output logic [32*NRET-1:0]  o_rvfi_mem_addr,
    output logic [4*NRET-1:0]   o_rvfi_mem_rmask,
    output logic [4*NRET-1:0]   o_rvfi_mem_wmask,
    output logic [32*NRET-1:0]  o_rvfi_mem_rdata,
    output logic [32*NRET-1:0]  o_rvfi_mem_wdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mstatus_rmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mstatus_wmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mstatus_rdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mstatus_wdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_misa_rmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_misa_wmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_misa_rdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_misa_wdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mie_rmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mie_wmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mie_rdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mie_wdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mtvec_rmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mtvec_wmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mtvec_rdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mtvec_wdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mscratch_rmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mscratch_wmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mscratch_rdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mscratch_wdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mepc_rmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mepc_wmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mepc_rdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mepc_wdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mcause_rmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mcause_wmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mcause_rdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mcause_wdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mtval_rmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mtval_wmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mtval_rdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mtval_wdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mip_rmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mip_wmask,
    output logic [32*NRET-1:0]  o_rvfi_csr_mip_rdata,
    output logic [32*NRET-1:0]  o_rvfi_csr_mip_wdata,
    output logic [64*NRET-1:0]  o_rvfi_csr_mcycle_rmask,
    output logic [64*NRET-1:0]  o_rvfi_csr_mcycle_wmask,
    output logic [64*NRET-1:0]  o_rvfi_csr_mcycle_rdata,
    output logic [64*NRET-1:0]  o_rvfi_csr_mcycle_wdata,
    output logic [64*NRET-1:0]  o_rvfi_csr_minstret_rmask,
    output logic [64*NRET-1:0]  o_rvfi_csr_minstret_wmask,
    output logic [64*NRET-1:0]  o_rvfi_csr_minstret_rdata,
    output logic [64*NRET-1:0]  o_rvfi_csr_minstret_wdata
);

`ifndef ALTERA_RESERVED_QIS  // Quartus has no $error at elaboration; lint checks its builds
    generate
        if (NRET != 1 || FETCH_WIDTH != 1) begin : g_width_check
            $error("inorder_core: NRET and FETCH_WIDTH must be 1");
        end
        if (IMEM_MAX_OUTSTANDING < 1 || DMEM_MAX_OUTSTANDING < 1) begin : g_outstanding_check
            $error("inorder_core: at least one request per port must be allowed");
        end
    endgenerate
`endif

    // Exception causes (spec section 1.1).
    localparam logic [3:0] CAUSE_INSN_MISALIGNED = 4'd0;
    localparam logic [3:0] CAUSE_INSN_FAULT = 4'd1;
    localparam logic [3:0] CAUSE_ILLEGAL = 4'd2;
    localparam logic [3:0] CAUSE_BREAKPOINT = 4'd3;
    localparam logic [3:0] CAUSE_LOAD_MISALIGNED = 4'd4;
    localparam logic [3:0] CAUSE_LOAD_FAULT = 4'd5;
    localparam logic [3:0] CAUSE_STORE_MISALIGNED = 4'd6;
    localparam logic [3:0] CAUSE_STORE_FAULT = 4'd7;
    localparam logic [3:0] CAUSE_ECALL_M = 4'd11;

    // An instruction with an exception keeps its registers for RVFI, but its
    // class is CLASS_ILLEGAL and its rd is 0 from the stage that finds the
    // exception on, so no later stage does anything else for it than the trap.
    typedef struct packed {
        logic [31:0] pc;
        logic [31:0] insn;
        decoded_t    dec;
        logic [31:0] rs1_data;
        logic [31:0] rs2_data;
        logic        exc;
        logic [3:0]  cause;
        logic [31:0] tval;
    } ex_t;

    typedef struct packed {
        logic [31:0]  pc;
        logic [31:0]  next_pc;   // unless MEM redirects
        logic [31:0]  insn;
        instr_class_e cls;
        logic [4:0]   rs1;
        logic [4:0]   rs2;
        logic [4:0]   rd;
        logic [31:0]  rs1_data;
        logic [31:0]  rs2_data;  // also the store data
        logic [31:0]  result;    // register value, memory address or CSR operand
        logic [1:0]   mem_size;
        logic         mem_unsigned;
        csr_op_e      csr_op;
        logic         csr_write;
        logic [11:0]  csr_addr;
        logic         exc;
        logic [3:0]   cause;
        logic [31:0]  tval;
    } mem_t;

    typedef struct packed {
        logic        load;
        logic        store;
        logic [4:0]  rd;
        logic [31:0] result;     // the address for a load
        logic [1:0]  mem_size;
        logic        mem_unsigned;
    } wb_t;

    logic ex_valid_q, mem_valid_q, wb_valid_q;
    ex_t  ex_q, ex_d;
    mem_t mem_q, mem_d;
    wb_t  wb_q, wb_d;

    logic id_go, ex_go, mem_go, wb_go;
    logic ex_ready, mem_ready, wb_ready;    // the stage can take an instruction

    logic        ex_redirect, mem_redirect;
    logic [31:0] ex_target, mem_target;

    // =============================================================== IF

    logic        id_valid, id_ready, id_fault;
    logic [31:0] id_pc, id_word;

    fetch_unit #(
        .RESET_PC       (RESET_PC),
        .PMA_REGIONS    (PMA_REGIONS),
        .PMA_BASE       (PMA_BASE),
        .PMA_SIZE       (PMA_SIZE),
        .PMA_ATTR       (PMA_ATTR),
        .MAX_OUTSTANDING(IMEM_MAX_OUTSTANDING)
    ) u_fetch_unit (
        .clk          (clk),
        .rst          (rst),
        .i_redirect   (ex_redirect || mem_redirect),
        .i_redirect_pc(mem_redirect ? mem_target : ex_target),
        .o_req_valid  (o_imem_req_valid),
        .i_req_ready  (i_imem_req_ready),
        .o_req_addr   (o_imem_req_addr),
        .i_rsp_valid  (i_imem_rsp_valid),
        .i_rsp_data   (i_imem_rsp_data[31:0]),
        .o_valid      (id_valid),   // 0 in the cycle of a redirect
        .i_ready      (id_ready),
        .o_pc         (id_pc),
        .o_insn       (id_word),
        .o_fault      (id_fault)
    );

    // =============================================================== ID

    decoded_t    id_dec;
    logic [31:0] id_insn, id_rs1_data, id_rs2_data;
    logic        id_csr_legal, id_load_use;
    logic [31:0] wb_value;

    decoder u_decoder (
        .i_insn   (id_word),
        .o_decoded(id_dec),
        .o_insn   (id_insn)
    );

    regfile u_regfile (
        .clk       (clk),
        .rst       (rst),
        .i_rs1_addr(id_dec.rs1),
        .o_rs1_data(id_rs1_data),
        .i_rs2_addr(id_dec.rs2),
        .o_rs2_data(id_rs2_data),
        .i_we      (wb_go),
        .i_rd_addr (wb_q.rd),
        .i_rd_data (wb_value)
    );

    always_comb begin
        ex_d.pc       = id_pc;
        ex_d.insn     = id_insn;
        ex_d.dec      = id_dec;
        ex_d.rs1_data = id_rs1_data;
        ex_d.rs2_data = id_rs2_data;
        ex_d.exc      = 1'b1;
        ex_d.cause    = '0;
        ex_d.tval     = '0;

        if (id_fault) begin
            ex_d.cause = CAUSE_INSN_FAULT;
            ex_d.tval  = id_pc;
        end else if (id_dec.cls == CLASS_ILLEGAL || (id_dec.cls == CLASS_CSR && !id_csr_legal)) begin
            ex_d.cause = CAUSE_ILLEGAL;
            ex_d.tval  = id_insn;
        end else if (id_dec.cls == CLASS_ECALL) begin
            ex_d.cause = CAUSE_ECALL_M;
        end else if (id_dec.cls == CLASS_EBREAK) begin
            ex_d.cause = CAUSE_BREAKPOINT;
            ex_d.tval  = id_pc;
        end else begin
            ex_d.exc   = 1'b0;
        end

        if (ex_d.exc) begin
            ex_d.dec.cls = CLASS_ILLEGAL;
            ex_d.dec.rd  = '0;
        end
    end

    // The data of a load in EX reaches a dependent instruction from WB at the
    // earliest, so the instruction waits one cycle here.
    assign id_load_use = id_valid && ex_valid_q && ex_q.dec.cls == CLASS_LOAD && ex_q.dec.rd != '0 &&
        (ex_q.dec.rd == id_dec.rs1 || ex_q.dec.rd == id_dec.rs2);

    assign id_ready    = ex_ready && !id_load_use;
    assign id_go       = id_valid && id_ready;

    // =============================================================== EX

    // ------------------------------------------------ operands, forwarding

    logic [31:0] ex_rs1, ex_rs2;
    logic        ex_rs1_ready, ex_rs2_ready;
    logic        mem_has_value, wb_has_value;

    // A load has its value only in WB, once the response is there. A CSR
    // instruction in MEM has none either, but the instructions behind it are
    // dropped when it leaves MEM, so what they compute does not matter.
    assign mem_has_value = mem_q.cls != CLASS_LOAD;
    assign wb_has_value  = !wb_q.load || i_dmem_rsp_valid;

    // The youngest older instruction that writes the register provides it.
    always_comb begin
        ex_rs1       = ex_q.rs1_data;
        ex_rs1_ready = 1'b1;
        if (ex_q.dec.rs1 != '0) begin
            if (mem_valid_q && mem_q.rd == ex_q.dec.rs1) begin
                ex_rs1       = mem_q.result;
                ex_rs1_ready = mem_has_value;
            end else if (wb_valid_q && wb_q.rd == ex_q.dec.rs1) begin
                ex_rs1       = wb_value;
                ex_rs1_ready = wb_has_value;
            end
        end
    end

    always_comb begin
        ex_rs2       = ex_q.rs2_data;
        ex_rs2_ready = 1'b1;
        if (ex_q.dec.rs2 != '0) begin
            if (mem_valid_q && mem_q.rd == ex_q.dec.rs2) begin
                ex_rs2       = mem_q.result;
                ex_rs2_ready = mem_has_value;
            end else if (wb_valid_q && wb_q.rd == ex_q.dec.rs2) begin
                ex_rs2       = wb_value;
                ex_rs2_ready = wb_has_value;
            end
        end
    end

    // --------------------------------------------------------- ALU, target

    logic [31:0] alu_a, alu_b, alu_result, target_sum;
    logic        branch_true, ex_taken;

    always_comb begin
        unique case (ex_q.dec.alu_a)
            ALU_A_PC:   alu_a = ex_q.pc;
            ALU_A_ZERO: alu_a = '0;
            default:    alu_a = ex_rs1;
        endcase
        unique case (ex_q.dec.alu_b)
            ALU_B_IMM:  alu_b = ex_q.dec.imm;
            ALU_B_FOUR: alu_b = 32'd4;
            default:    alu_b = ex_rs2;
        endcase
    end

    alu u_alu (
        .i_op    (ex_q.dec.alu_op),
        .i_a     (alu_a),
        .i_b     (alu_b),
        .o_result(alu_result)
    );

    branch_compare u_branch_compare (
        .i_op   (ex_q.dec.branch_op),
        .i_a    (ex_rs1),
        .i_b    (ex_rs2),
        .o_taken(branch_true)
    );

    assign ex_taken   = ex_q.dec.cls == CLASS_JAL || ex_q.dec.cls == CLASS_JALR ||
        (ex_q.dec.cls == CLASS_BRANCH && branch_true);
    assign target_sum = (ex_q.dec.cls == CLASS_JALR ? ex_rs1 : ex_q.pc) + ex_q.dec.imm;
    // Bit 0 is 0 anyway for a branch or JAL; JALR clears it.
    assign ex_target  = target_sum & ~32'd1;

    // ----------------------------------------------------- multiply/divide

    logic        ex_muldiv, md_start, md_ready, md_started_q, md_valid;
    logic [31:0] md_result;

    assign ex_muldiv = ex_valid_q && ex_q.dec.cls == CLASS_MULDIV;
    assign md_start  = ex_muldiv && !md_started_q && ex_rs1_ready && ex_rs2_ready;

    muldiv u_muldiv (
        .clk     (clk),
        .rst     (rst),
        .i_flush (mem_redirect),
        .i_valid (md_start),
        .o_ready (md_ready),
        .i_op    (ex_q.dec.muldiv_op),
        .i_a     (ex_rs1),
        .i_b     (ex_rs2),
        .o_valid (md_valid),
        .i_ready (mem_ready),
        .o_result(md_result)
    );

    always_ff @(posedge clk) begin
        if (rst || ex_go || mem_redirect) md_started_q <= 1'b0;
        else if (md_start && md_ready) md_started_q <= 1'b1;
    end

    // ------------------------------------------- exceptions, result to MEM

    logic       ex_misaligned;
    /* verilator lint_off UNUSEDSIGNAL */
    logic [3:0] ex_attr;  // a data access does not need the execute and I/O bits
    /* verilator lint_on UNUSEDSIGNAL */

    pma_check #(
        .PMA_REGIONS(PMA_REGIONS),
        .PMA_BASE   (PMA_BASE),
        .PMA_SIZE   (PMA_SIZE),
        .PMA_ATTR   (PMA_ATTR)
    ) u_pma_check (
        .i_addr(alu_result),
        .o_attr(ex_attr)
    );

    assign ex_misaligned = (ex_q.dec.mem_size == 2'd1 && alu_result[0]) ||
        (ex_q.dec.mem_size == 2'd2 && alu_result[1:0] != 2'b00);

    always_comb begin
        mem_d.pc           = ex_q.pc;
        mem_d.next_pc      = ex_taken ? ex_target : ex_q.pc + 32'd4;
        mem_d.insn         = ex_q.insn;
        mem_d.cls          = ex_q.dec.cls;
        mem_d.rs1          = ex_q.dec.rs1;
        mem_d.rs2          = ex_q.dec.rs2;
        mem_d.rd           = ex_q.dec.rd;
        mem_d.rs1_data     = ex_rs1;
        mem_d.rs2_data     = ex_rs2;
        mem_d.mem_size     = ex_q.dec.mem_size;
        mem_d.mem_unsigned = ex_q.dec.mem_unsigned;
        mem_d.csr_op       = ex_q.dec.csr_op;
        mem_d.csr_write    = ex_q.dec.csr_write;
        mem_d.csr_addr     = ex_q.dec.csr_addr;
        mem_d.exc          = ex_q.exc;
        mem_d.cause        = ex_q.cause;
        mem_d.tval         = ex_q.tval;

        unique case (ex_q.dec.cls)
            CLASS_MULDIV: mem_d.result = md_result;
            CLASS_CSR:    mem_d.result = ex_q.dec.csr_use_imm ? ex_q.dec.imm : ex_rs1;
            default:      mem_d.result = alu_result;
        endcase

        if (ex_taken && ex_target[1]) begin
            mem_d.exc   = 1'b1;
            mem_d.cause = CAUSE_INSN_MISALIGNED;
            mem_d.tval  = ex_target;
        end
        // A misaligned access takes priority over an access fault.
        if (ex_q.dec.cls == CLASS_LOAD && (ex_misaligned || !ex_attr[0])) begin
            mem_d.exc   = 1'b1;
            mem_d.cause = ex_misaligned ? CAUSE_LOAD_MISALIGNED : CAUSE_LOAD_FAULT;
            mem_d.tval  = alu_result;
        end
        if (ex_q.dec.cls == CLASS_STORE && (ex_misaligned || !ex_attr[1])) begin
            mem_d.exc   = 1'b1;
            mem_d.cause = ex_misaligned ? CAUSE_STORE_MISALIGNED : CAUSE_STORE_FAULT;
            mem_d.tval  = alu_result;
        end

        if (mem_d.exc) begin
            mem_d.cls = CLASS_ILLEGAL;
            mem_d.rd  = '0;
        end
    end

    assign ex_go       = ex_valid_q && mem_ready && !mem_redirect && ex_rs1_ready && ex_rs2_ready &&
        (!ex_muldiv || (md_started_q && md_valid));
    assign ex_ready    = !ex_valid_q || ex_go;
    assign ex_redirect = ex_go && ex_taken && !ex_target[1];

    always_ff @(posedge clk) begin
        if (rst || mem_redirect) ex_valid_q <= 1'b0;
        else if (ex_ready) ex_valid_q <= id_go;

        if (id_go) begin
            ex_q <= ex_d;
        end else begin
            // While the instruction waits, the one that provides an operand can
            // leave WB, so the operand is kept as soon as it is there.
            if (ex_rs1_ready) ex_q.rs1_data <= ex_rs1;
            if (ex_rs2_ready) ex_q.rs2_data <= ex_rs2;
        end
    end

    // ============================================================== MEM

    logic        mem_access, mem_requested_q, mem_accepted;
    logic        mem_csr, mem_mret, mem_trap;
    logic [31:0] csr_rdata, csr_wdata, trap_target, mepc;
    /* verilator lint_off UNUSEDSIGNAL */
    logic [5:0]  events;  // with NUM_HPM < 6, the last ones are not counted
    /* verilator lint_on UNUSEDSIGNAL */
    csr_state_t  csr_state, csr_state_next;

    // ------------------------------------------------------- data request

    assign mem_access       = mem_valid_q && (mem_q.cls == CLASS_LOAD || mem_q.cls == CLASS_STORE);
    assign mem_accepted     = mem_requested_q || (o_dmem_req_valid && i_dmem_req_ready);

    // At most two requests are in flight: this one and that of the instruction
    // in WB. With a limit of one, this one waits until WB is empty.
    assign o_dmem_req_valid = mem_access && !mem_requested_q &&
        (DMEM_MAX_OUTSTANDING > 1 || !(wb_valid_q && (wb_q.load || wb_q.store)));
    assign o_dmem_req_addr  = mem_q.result;
    assign o_dmem_req_we    = mem_q.cls == CLASS_STORE;
    assign o_dmem_req_size  = mem_q.mem_size;

    logic [3:0] store_strobe;

    store_align u_store_align (
        .i_offset(mem_q.result[1:0]),
        .i_size  (mem_q.mem_size),
        .i_data  (mem_q.rs2_data),
        .o_wdata (o_dmem_req_wdata),
        .o_wstrb (store_strobe)
    );

    assign o_dmem_req_wstrb = o_dmem_req_we ? store_strobe : 4'b0000;

    // ------------------------------------------------------------- commit

    // WB is empty or done, so for FENCE.I every earlier write is complete.
    assign mem_go       = mem_valid_q && wb_ready && (!mem_access || mem_accepted);
    assign mem_ready    = !mem_valid_q || mem_go;

    assign mem_csr      = mem_go && mem_q.cls == CLASS_CSR;
    assign mem_mret     = mem_go && mem_q.cls == CLASS_MRET;
    assign mem_trap     = mem_go && mem_q.exc;
    assign mem_redirect = mem_csr || mem_mret || mem_trap || (mem_go && mem_q.cls == CLASS_FENCE_I);

    always_comb begin
        if (mem_q.exc) mem_target = trap_target;
        else if (mem_q.cls == CLASS_MRET) mem_target = mepc;
        else mem_target = mem_q.pc + 32'd4;
    end

    csr_file #(
        .NRET   (NRET),
        .NUM_HPM(NUM_HPM)
    ) u_csr_file (
        .clk          (clk),
        .rst          (rst),
        .i_query_addr (id_dec.csr_addr),
        .i_query_write(id_dec.csr_write),
        .o_query_legal(id_csr_legal),
        .i_csr_valid  (mem_csr),
        .i_csr_op     (mem_q.csr_op),
        .i_csr_write  (mem_q.csr_write),
        .i_csr_addr   (mem_q.csr_addr),
        .i_csr_operand(mem_q.result),
        .o_csr_rdata  (csr_rdata),
        .o_csr_wdata  (csr_wdata),
        .i_trap_valid (mem_trap),
        .i_trap_pc    (mem_q.pc),
        .i_trap_cause ({28'b0, mem_q.cause}),
        .i_trap_tval  (mem_q.tval),
        .i_mret       (mem_mret),
        .o_trap_target(trap_target),
        .o_mepc       (mepc),
        .i_retire     (mem_go && !mem_q.exc),
        .i_hpm_event  (NUM_HPM'(events)),
        .o_state      (csr_state),
        .o_state_next (csr_state_next)
    );

    always_comb begin
        wb_d.load         = mem_q.cls == CLASS_LOAD;
        wb_d.store        = mem_q.cls == CLASS_STORE;
        wb_d.rd           = mem_q.rd;
        wb_d.result       = mem_q.cls == CLASS_CSR ? csr_rdata : mem_q.result;
        wb_d.mem_size     = mem_q.mem_size;
        wb_d.mem_unsigned = mem_q.mem_unsigned;
    end

    always_ff @(posedge clk) begin
        if (rst) mem_valid_q <= 1'b0;
        else if (mem_ready) mem_valid_q <= ex_go;

        if (rst || mem_go) mem_requested_q <= 1'b0;
        else if (o_dmem_req_valid && i_dmem_req_ready) mem_requested_q <= 1'b1;

        if (ex_go) mem_q <= mem_d;
    end

    // =============================================================== WB

    logic [31:0] load_value;

    load_align u_load_align (
        .i_offset  (wb_q.result[1:0]),
        .i_size    (wb_q.mem_size),
        .i_unsigned(wb_q.mem_unsigned),
        .i_rdata   (i_dmem_rsp_rdata),
        .o_data    (load_value)
    );

    assign wb_value = wb_q.load ? load_value : wb_q.result;

    // Responses come in order, and only WB and MEM can have a request in
    // flight, so a response always belongs to the instruction in WB.
    assign wb_go    = wb_valid_q && (!(wb_q.load || wb_q.store) || i_dmem_rsp_valid);
    assign wb_ready = !wb_valid_q || wb_go;

    always_ff @(posedge clk) begin
        if (rst) wb_valid_q <= 1'b0;
        else if (wb_ready) wb_valid_q <= mem_go;

        if (mem_go) wb_q <= wb_d;
    end

    // ================================================ performance counters

    // Event i counts in mhpmcounter(3+i) (spec section 5.2). At most one of the
    // four stall events happens in a cycle: that of the oldest instruction that
    // waits. An instruction in EX whose operand is not ready waits for a load, so
    // for the data memory.
    logic stall_dmem, stall_muldiv;

    assign stall_dmem   = (wb_valid_q && !wb_go) || (mem_access && !mem_accepted) ||
        (ex_valid_q && !(ex_rs1_ready && ex_rs2_ready));
    assign stall_muldiv = ex_muldiv && !md_valid;

    assign events[0]    = id_load_use && !stall_dmem;
    assign events[1]    = stall_muldiv && !stall_dmem;
    assign events[2]    = !id_valid && !stall_dmem && !stall_muldiv;
    assign events[3]    = stall_dmem;
    assign events[4]    = ex_redirect;
    assign events[5]    = mem_redirect;

    // ============================================================= RVFI

    rvfi_port #(
        .RVFI_EN(RVFI_EN)
    ) u_rvfi_port (
        .clk         (clk),
        .rst         (rst),
        .i_commit    (mem_go),
        .i_pc        (mem_q.pc),
        .i_next_pc   (mem_redirect ? mem_target : mem_q.next_pc),
        .i_insn      (mem_q.insn),
        .i_trap      (mem_q.exc),
        .i_rs1       (mem_q.rs1),
        .i_rs2       (mem_q.rs2),
        .i_rd        (mem_q.rd),
        .i_rs1_data  (mem_q.rs1_data),
        .i_rs2_data  (mem_q.rs2_data),
        .i_load      (wb_d.load),
        .i_store     (wb_d.store),
        .i_mem_addr  (mem_q.result),
        .i_mem_size  (mem_q.mem_size),
        .i_csr_valid (mem_csr),
        .i_csr_write (mem_q.csr_write),
        .i_csr_addr  (mem_q.csr_addr),
        .i_csr_wdata (csr_wdata),
        .i_mret      (mem_mret),
        .i_state     (csr_state),
        .i_state_next(csr_state_next),
        .i_retire    (wb_go),
        .i_rd_wdata  (wb_value),
        .i_load_word (i_dmem_rsp_rdata),
        .o_rvfi_valid                 (o_rvfi_valid),
        .o_rvfi_order                 (o_rvfi_order),
        .o_rvfi_insn                  (o_rvfi_insn),
        .o_rvfi_trap                  (o_rvfi_trap),
        .o_rvfi_halt                  (o_rvfi_halt),
        .o_rvfi_intr                  (o_rvfi_intr),
        .o_rvfi_mode                  (o_rvfi_mode),
        .o_rvfi_ixl                   (o_rvfi_ixl),
        .o_rvfi_rs1_addr              (o_rvfi_rs1_addr),
        .o_rvfi_rs2_addr              (o_rvfi_rs2_addr),
        .o_rvfi_rs1_rdata             (o_rvfi_rs1_rdata),
        .o_rvfi_rs2_rdata             (o_rvfi_rs2_rdata),
        .o_rvfi_rd_addr               (o_rvfi_rd_addr),
        .o_rvfi_rd_wdata              (o_rvfi_rd_wdata),
        .o_rvfi_pc_rdata              (o_rvfi_pc_rdata),
        .o_rvfi_pc_wdata              (o_rvfi_pc_wdata),
        .o_rvfi_mem_addr              (o_rvfi_mem_addr),
        .o_rvfi_mem_rmask             (o_rvfi_mem_rmask),
        .o_rvfi_mem_wmask             (o_rvfi_mem_wmask),
        .o_rvfi_mem_rdata             (o_rvfi_mem_rdata),
        .o_rvfi_mem_wdata             (o_rvfi_mem_wdata),
        .o_rvfi_csr_mstatus_rmask     (o_rvfi_csr_mstatus_rmask),
        .o_rvfi_csr_mstatus_wmask     (o_rvfi_csr_mstatus_wmask),
        .o_rvfi_csr_mstatus_rdata     (o_rvfi_csr_mstatus_rdata),
        .o_rvfi_csr_mstatus_wdata     (o_rvfi_csr_mstatus_wdata),
        .o_rvfi_csr_misa_rmask        (o_rvfi_csr_misa_rmask),
        .o_rvfi_csr_misa_wmask        (o_rvfi_csr_misa_wmask),
        .o_rvfi_csr_misa_rdata        (o_rvfi_csr_misa_rdata),
        .o_rvfi_csr_misa_wdata        (o_rvfi_csr_misa_wdata),
        .o_rvfi_csr_mie_rmask         (o_rvfi_csr_mie_rmask),
        .o_rvfi_csr_mie_wmask         (o_rvfi_csr_mie_wmask),
        .o_rvfi_csr_mie_rdata         (o_rvfi_csr_mie_rdata),
        .o_rvfi_csr_mie_wdata         (o_rvfi_csr_mie_wdata),
        .o_rvfi_csr_mtvec_rmask       (o_rvfi_csr_mtvec_rmask),
        .o_rvfi_csr_mtvec_wmask       (o_rvfi_csr_mtvec_wmask),
        .o_rvfi_csr_mtvec_rdata       (o_rvfi_csr_mtvec_rdata),
        .o_rvfi_csr_mtvec_wdata       (o_rvfi_csr_mtvec_wdata),
        .o_rvfi_csr_mscratch_rmask    (o_rvfi_csr_mscratch_rmask),
        .o_rvfi_csr_mscratch_wmask    (o_rvfi_csr_mscratch_wmask),
        .o_rvfi_csr_mscratch_rdata    (o_rvfi_csr_mscratch_rdata),
        .o_rvfi_csr_mscratch_wdata    (o_rvfi_csr_mscratch_wdata),
        .o_rvfi_csr_mepc_rmask        (o_rvfi_csr_mepc_rmask),
        .o_rvfi_csr_mepc_wmask        (o_rvfi_csr_mepc_wmask),
        .o_rvfi_csr_mepc_rdata        (o_rvfi_csr_mepc_rdata),
        .o_rvfi_csr_mepc_wdata        (o_rvfi_csr_mepc_wdata),
        .o_rvfi_csr_mcause_rmask      (o_rvfi_csr_mcause_rmask),
        .o_rvfi_csr_mcause_wmask      (o_rvfi_csr_mcause_wmask),
        .o_rvfi_csr_mcause_rdata      (o_rvfi_csr_mcause_rdata),
        .o_rvfi_csr_mcause_wdata      (o_rvfi_csr_mcause_wdata),
        .o_rvfi_csr_mtval_rmask       (o_rvfi_csr_mtval_rmask),
        .o_rvfi_csr_mtval_wmask       (o_rvfi_csr_mtval_wmask),
        .o_rvfi_csr_mtval_rdata       (o_rvfi_csr_mtval_rdata),
        .o_rvfi_csr_mtval_wdata       (o_rvfi_csr_mtval_wdata),
        .o_rvfi_csr_mip_rmask         (o_rvfi_csr_mip_rmask),
        .o_rvfi_csr_mip_wmask         (o_rvfi_csr_mip_wmask),
        .o_rvfi_csr_mip_rdata         (o_rvfi_csr_mip_rdata),
        .o_rvfi_csr_mip_wdata         (o_rvfi_csr_mip_wdata),
        .o_rvfi_csr_mcycle_rmask      (o_rvfi_csr_mcycle_rmask),
        .o_rvfi_csr_mcycle_wmask      (o_rvfi_csr_mcycle_wmask),
        .o_rvfi_csr_mcycle_rdata      (o_rvfi_csr_mcycle_rdata),
        .o_rvfi_csr_mcycle_wdata      (o_rvfi_csr_mcycle_wdata),
        .o_rvfi_csr_minstret_rmask    (o_rvfi_csr_minstret_rmask),
        .o_rvfi_csr_minstret_wmask    (o_rvfi_csr_minstret_wmask),
        .o_rvfi_csr_minstret_rdata    (o_rvfi_csr_minstret_rdata),
        .o_rvfi_csr_minstret_wdata    (o_rvfi_csr_minstret_wdata)
    );

endmodule

// Machine-mode CSRs, trap state and performance counters (spec sections 1.1,
// 4 and 5).
//
// Legality query (combinational, any time):
//   i_query_addr, i_query_write   CSR address, and whether it is written
//   o_query_legal                 0: the access raises illegal instruction
//
// CSR access, by an instruction that commits in this cycle:
//   i_csr_valid     a CSR instruction commits; its access must be legal
//   i_csr_op        write, set or clear (core_pkg::csr_op_e)
//   i_csr_write     0: only read (CSRRS and CSRRC with a zero operand field)
//   i_csr_addr, i_csr_operand
//   o_csr_rdata     value before the instruction, valid with i_csr_addr
//   o_csr_wdata     value the instruction writes, before legalization (RVFI
//                   rule W1, spec section 10.2)
//
// Trap entry and MRET, by an instruction that commits in this cycle:
//   i_trap_valid, i_trap_pc, i_trap_cause, i_trap_tval
//   i_mret
//   At most one of i_csr_valid, i_trap_valid and i_mret is 1.
//   o_trap_target   mtvec base: handler address of every exception
//   o_mepc          return address of MRET
//
// Counters:
//   i_retire        number of instructions that retire in this cycle; a CSR
//                   instruction counts itself, a trapping one does not
//   i_hpm_event     event of mhpmcounter(3+i) happens in this cycle
//   A counter that is written in a cycle takes the written value and does not
//   count in that cycle.
//
// o_state is the current value of the CSRs on the RVFI port, o_state_next
// their value after this cycle.
module csr_file
    import core_pkg::*;
#(
    parameter int NRET    = 1,  // most instructions retired per cycle
    parameter int NUM_HPM = 6   // custom counters, 1 to 29
) (
    input  logic                      clk,
    input  logic                      rst,

    input  logic [11:0]               i_query_addr,
    input  logic                      i_query_write,
    output logic                      o_query_legal,

    input  logic                      i_csr_valid,
    input  csr_op_e                   i_csr_op,
    input  logic                      i_csr_write,
    input  logic [11:0]               i_csr_addr,
    input  logic [31:0]               i_csr_operand,
    output logic [31:0]               o_csr_rdata,
    output logic [31:0]               o_csr_wdata,

    input  logic                      i_trap_valid,
    input  logic [31:0]               i_trap_pc,
    input  logic [31:0]               i_trap_cause,
    input  logic [31:0]               i_trap_tval,
    input  logic                      i_mret,
    output logic [31:0]               o_trap_target,
    output logic [31:0]               o_mepc,

    input  logic [$clog2(NRET+1)-1:0] i_retire,
    input  logic [NUM_HPM-1:0]        i_hpm_event,

    output csr_state_t                o_state,
    output csr_state_t                o_state_next
);

    localparam logic [11:0] CSR_MSTATUS = 12'h300;
    localparam logic [11:0] CSR_MISA = 12'h301;
    localparam logic [11:0] CSR_MIE = 12'h304;
    localparam logic [11:0] CSR_MTVEC = 12'h305;
    localparam logic [11:0] CSR_MSTATUSH = 12'h310;
    localparam logic [11:0] CSR_MCOUNTINHIBIT = 12'h320;
    localparam logic [11:0] CSR_MSCRATCH = 12'h340;
    localparam logic [11:0] CSR_MEPC = 12'h341;
    localparam logic [11:0] CSR_MCAUSE = 12'h342;
    localparam logic [11:0] CSR_MTVAL = 12'h343;
    localparam logic [11:0] CSR_MIP = 12'h344;
    localparam logic [11:0] CSR_TSELECT = 12'h7A0;
    localparam logic [11:0] CSR_TDATA1 = 12'h7A1;
    localparam logic [11:0] CSR_TDATA2 = 12'h7A2;
    localparam logic [11:0] CSR_TDATA3 = 12'h7A3;
    localparam logic [11:0] CSR_TINFO = 12'h7A4;
    localparam logic [11:0] CSR_MCONTEXT = 12'h7A8;
    localparam logic [11:0] CSR_MCYCLE = 12'hB00;
    localparam logic [11:0] CSR_MINSTRET = 12'hB02;
    localparam logic [11:0] CSR_MCYCLEH = 12'hB80;
    localparam logic [11:0] CSR_MINSTRETH = 12'hB82;
    localparam logic [11:0] CSR_MVENDORID = 12'hF11;
    localparam logic [11:0] CSR_MARCHID = 12'hF12;
    localparam logic [11:0] CSR_MIMPID = 12'hF13;
    localparam logic [11:0] CSR_MHARTID = 12'hF14;
    localparam logic [11:0] CSR_MCONFIGPTR = 12'hF15;

    // Bits 11:5 of the ranges mhpmevent3-31, mhpmcounter3-31 and
    // mhpmcounter3h-31h; bits 4:0 are the counter number.
    localparam logic [6:0] RANGE_EVENT = 7'(12'h320 >> 5);
    localparam logic [6:0] RANGE_COUNTER = 7'(12'hB00 >> 5);
    localparam logic [6:0] RANGE_COUNTERH = 7'(12'hB80 >> 5);

    localparam logic [31:0] MSTATUS_MPP = 32'h0000_1800;  // hardwired
    localparam int MSTATUS_MIE = 3;
    localparam int MSTATUS_MPIE = 7;
    localparam logic [31:0] MISA = 32'h4000_1100;  // RV32IM
    localparam logic [31:0] MIE_MASK = 32'h0000_0888;
    localparam logic [31:0] MTVEC_MASK = 32'hFFFF_FFFD;
    localparam logic [31:0] MEPC_MASK = 32'hFFFF_FFFC;

`ifndef ALTERA_RESERVED_QIS  // Quartus has no $error at elaboration; lint checks its builds
    generate
        if (NUM_HPM < 1 || NUM_HPM > 29) begin : g_num_hpm_check
            $error("csr_file: NUM_HPM must be 1 to 29");
        end
    endgenerate
`endif

    // ------------------------------------------------------------ legality

    logic query_exists;

    always_comb begin
        unique case (i_query_addr)
            CSR_MSTATUS, CSR_MISA, CSR_MIE, CSR_MTVEC, CSR_MSTATUSH, CSR_MCOUNTINHIBIT,
            CSR_MSCRATCH, CSR_MEPC, CSR_MCAUSE, CSR_MTVAL, CSR_MIP,
            CSR_TSELECT, CSR_TDATA1, CSR_TDATA2, CSR_TDATA3, CSR_TINFO, CSR_MCONTEXT,
            CSR_MCYCLE, CSR_MINSTRET, CSR_MCYCLEH, CSR_MINSTRETH,
            CSR_MVENDORID, CSR_MARCHID, CSR_MIMPID, CSR_MHARTID, CSR_MCONFIGPTR:
            query_exists = 1'b1;
            default:
            query_exists = i_query_addr[4:0] >= 5'd3 &&
                (i_query_addr[11:5] == RANGE_EVENT || i_query_addr[11:5] == RANGE_COUNTER ||
                 i_query_addr[11:5] == RANGE_COUNTERH);
        endcase
    end

    // Addresses with the top two bits 11 are read-only.
    assign o_query_legal = query_exists && !(i_query_write && i_query_addr[11:10] == 2'b11);

    // --------------------------------------------------------------- state

    csr_state_t state_q, state_d;
    logic [5:0]               mcontext_q, mcontext_d;
    logic [NUM_HPM-1:0][63:0] hpm_q, hpm_d;

    assign o_state       = state_q;
    assign o_state_next  = state_d;
    assign o_trap_target = {state_q.mtvec[31:2], 2'b00};
    assign o_mepc        = state_q.mepc;

    // ---------------------------------------------------------------- read

    always_comb begin
        unique case (i_csr_addr)
            CSR_MSTATUS:   o_csr_rdata = state_q.mstatus;
            CSR_MISA:      o_csr_rdata = state_q.misa;
            CSR_MIE:       o_csr_rdata = state_q.mie;
            CSR_MTVEC:     o_csr_rdata = state_q.mtvec;
            CSR_MSCRATCH:  o_csr_rdata = state_q.mscratch;
            CSR_MEPC:      o_csr_rdata = state_q.mepc;
            CSR_MCAUSE:    o_csr_rdata = state_q.mcause;
            CSR_MTVAL:     o_csr_rdata = state_q.mtval;
            CSR_MIP:       o_csr_rdata = state_q.mip;
            CSR_MCONTEXT:  o_csr_rdata = {26'b0, mcontext_q};
            CSR_MCYCLE:    o_csr_rdata = state_q.mcycle[31:0];
            CSR_MCYCLEH:   o_csr_rdata = state_q.mcycle[63:32];
            CSR_MINSTRET:  o_csr_rdata = state_q.minstret[31:0];
            CSR_MINSTRETH: o_csr_rdata = state_q.minstret[63:32];
            default: begin
                // The other CSRs read zero, except the implemented counters.
                o_csr_rdata = '0;
                for (int i = 0; i < NUM_HPM; i++) begin
                    if (i_csr_addr[4:0] == 5'(i + 3)) begin
                        if (i_csr_addr[11:5] == RANGE_EVENT) o_csr_rdata = i + 1;
                        if (i_csr_addr[11:5] == RANGE_COUNTER) o_csr_rdata = hpm_q[i][31:0];
                        if (i_csr_addr[11:5] == RANGE_COUNTERH) o_csr_rdata = hpm_q[i][63:32];
                    end
                end
            end
        endcase
    end

    always_comb begin
        unique case (i_csr_op)
            CSR_SET:   o_csr_wdata = o_csr_rdata | i_csr_operand;
            CSR_CLEAR: o_csr_wdata = o_csr_rdata & ~i_csr_operand;
            default:   o_csr_wdata = i_csr_operand;
        endcase
    end

    // -------------------------------------------------------------- update

    // Keeps only the two implemented bits of mstatus.
    function automatic logic [31:0] mstatus_value(input logic mpie, input logic mie);
        logic [31:0] value;
        value               = MSTATUS_MPP;
        value[MSTATUS_MPIE] = mpie;
        value[MSTATUS_MIE]  = mie;
        return value;
    endfunction

    always_comb begin
        state_d          = state_q;
        mcontext_d       = mcontext_q;

        state_d.mcycle   = state_q.mcycle + 64'd1;
        state_d.minstret = state_q.minstret + 64'(i_retire);
        for (int i = 0; i < NUM_HPM; i++) hpm_d[i] = hpm_q[i] + 64'(i_hpm_event[i]);

        if (i_csr_valid && i_csr_write) begin
            unique case (i_csr_addr)
                CSR_MSTATUS:
                state_d.mstatus = mstatus_value(o_csr_wdata[MSTATUS_MPIE], o_csr_wdata[MSTATUS_MIE]);
                CSR_MIE:       state_d.mie = o_csr_wdata & MIE_MASK;
                CSR_MTVEC:     state_d.mtvec = o_csr_wdata & MTVEC_MASK;
                CSR_MSCRATCH:  state_d.mscratch = o_csr_wdata;
                CSR_MEPC:      state_d.mepc = o_csr_wdata & MEPC_MASK;
                CSR_MCAUSE:    state_d.mcause = o_csr_wdata;
                CSR_MTVAL:     state_d.mtval = o_csr_wdata;
                CSR_MCONTEXT:  mcontext_d = o_csr_wdata[5:0];
                CSR_MCYCLE:    state_d.mcycle = {state_q.mcycle[63:32], o_csr_wdata};
                CSR_MCYCLEH:   state_d.mcycle = {o_csr_wdata, state_q.mcycle[31:0]};
                CSR_MINSTRET:  state_d.minstret = {state_q.minstret[63:32], o_csr_wdata};
                CSR_MINSTRETH: state_d.minstret = {o_csr_wdata, state_q.minstret[31:0]};
                default: begin
                    // Writes to read-only-zero CSRs are ignored.
                    for (int i = 0; i < NUM_HPM; i++) begin
                        if (i_csr_addr[4:0] == 5'(i + 3)) begin
                            if (i_csr_addr[11:5] == RANGE_COUNTER)
                                hpm_d[i] = {hpm_q[i][63:32], o_csr_wdata};
                            if (i_csr_addr[11:5] == RANGE_COUNTERH)
                                hpm_d[i] = {o_csr_wdata, hpm_q[i][31:0]};
                        end
                    end
                end
            endcase
        end

        if (i_trap_valid) begin
            state_d.mepc    = i_trap_pc & MEPC_MASK;
            state_d.mcause  = i_trap_cause;
            state_d.mtval   = i_trap_tval;
            state_d.mstatus = mstatus_value(state_q.mstatus[MSTATUS_MIE], 1'b0);
        end

        if (i_mret) state_d.mstatus = mstatus_value(1'b1, state_q.mstatus[MSTATUS_MPIE]);
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            state_q         <= '0;
            state_q.mstatus <= MSTATUS_MPP;
            state_q.misa    <= MISA;
            mcontext_q      <= '0;
            hpm_q           <= '0;
        end else begin
            state_q    <= state_d;
            mcontext_q <= mcontext_d;
            hpm_q      <= hpm_d;
        end
    end

endmodule

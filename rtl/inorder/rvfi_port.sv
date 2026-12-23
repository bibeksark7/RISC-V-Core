// RVFI retirement port of the in-order core (spec section 10).
//
// The record of an instruction is taken when it commits in MEM and leaves from
// WB, together with the load data:
//   i_commit     an instruction leaves MEM in this cycle; the inputs below
//                describe it. With i_trap it raised an exception: its register
//                number i_rd is 0 and it accesses no memory.
//   i_next_pc    address of the next instruction, the handler for a trap
//   i_csr_*      its CSR access; i_csr_wdata is the value before legalization
//   i_state, i_state_next   CSR values before and after the instruction
//   i_retire     the instruction in WB finishes in this cycle
//   i_rd_wdata   its register value; ignored when it writes no register
//   i_load_word  the aligned word returned by the data port
// The packet is on the port in the cycle of i_retire.
//
// RVFI_EN = 0 ties every output to zero, so that synthesis removes the logic
// and the pipeline registers that only feed it.
module rvfi_port
    import core_pkg::*;
#(
    parameter int RVFI_EN = 1
) (
    // Not used with RVFI_EN = 0.
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic        clk,
    input  logic        rst,

    input  logic        i_commit,
    input  logic [31:0] i_pc,
    input  logic [31:0] i_next_pc,
    input  logic [31:0] i_insn,
    input  logic        i_trap,
    input  logic [4:0]  i_rs1,
    input  logic [4:0]  i_rs2,
    input  logic [4:0]  i_rd,
    input  logic [31:0] i_rs1_data,
    input  logic [31:0] i_rs2_data,
    input  logic        i_load,
    input  logic        i_store,
    input  logic [31:0] i_mem_addr,
    input  logic [1:0]  i_mem_size,
    input  logic        i_csr_valid,
    input  logic        i_csr_write,
    input  logic [11:0] i_csr_addr,
    input  logic [31:0] i_csr_wdata,
    input  logic        i_mret,
    input  csr_state_t  i_state,
    input  csr_state_t  i_state_next,

    input  logic        i_retire,
    input  logic [31:0] i_rd_wdata,
    input  logic [31:0] i_load_word,
    /* verilator lint_on UNUSEDSIGNAL */

    output logic        o_rvfi_valid,
    output logic [63:0] o_rvfi_order,
    output logic [31:0] o_rvfi_insn,
    output logic        o_rvfi_trap,
    output logic        o_rvfi_halt,
    output logic        o_rvfi_intr,
    output logic [1:0]  o_rvfi_mode,
    output logic [1:0]  o_rvfi_ixl,
    output logic [4:0]  o_rvfi_rs1_addr,
    output logic [4:0]  o_rvfi_rs2_addr,
    output logic [31:0] o_rvfi_rs1_rdata,
    output logic [31:0] o_rvfi_rs2_rdata,
    output logic [4:0]  o_rvfi_rd_addr,
    output logic [31:0] o_rvfi_rd_wdata,
    output logic [31:0] o_rvfi_pc_rdata,
    output logic [31:0] o_rvfi_pc_wdata,
    output logic [31:0] o_rvfi_mem_addr,
    output logic [3:0]  o_rvfi_mem_rmask,
    output logic [3:0]  o_rvfi_mem_wmask,
    output logic [31:0] o_rvfi_mem_rdata,
    output logic [31:0] o_rvfi_mem_wdata,
    output logic [31:0] o_rvfi_csr_mstatus_rmask,
    output logic [31:0] o_rvfi_csr_mstatus_wmask,
    output logic [31:0] o_rvfi_csr_mstatus_rdata,
    output logic [31:0] o_rvfi_csr_mstatus_wdata,
    output logic [31:0] o_rvfi_csr_misa_rmask,
    output logic [31:0] o_rvfi_csr_misa_wmask,
    output logic [31:0] o_rvfi_csr_misa_rdata,
    output logic [31:0] o_rvfi_csr_misa_wdata,
    output logic [31:0] o_rvfi_csr_mie_rmask,
    output logic [31:0] o_rvfi_csr_mie_wmask,
    output logic [31:0] o_rvfi_csr_mie_rdata,
    output logic [31:0] o_rvfi_csr_mie_wdata,
    output logic [31:0] o_rvfi_csr_mtvec_rmask,
    output logic [31:0] o_rvfi_csr_mtvec_wmask,
    output logic [31:0] o_rvfi_csr_mtvec_rdata,
    output logic [31:0] o_rvfi_csr_mtvec_wdata,
    output logic [31:0] o_rvfi_csr_mscratch_rmask,
    output logic [31:0] o_rvfi_csr_mscratch_wmask,
    output logic [31:0] o_rvfi_csr_mscratch_rdata,
    output logic [31:0] o_rvfi_csr_mscratch_wdata,
    output logic [31:0] o_rvfi_csr_mepc_rmask,
    output logic [31:0] o_rvfi_csr_mepc_wmask,
    output logic [31:0] o_rvfi_csr_mepc_rdata,
    output logic [31:0] o_rvfi_csr_mepc_wdata,
    output logic [31:0] o_rvfi_csr_mcause_rmask,
    output logic [31:0] o_rvfi_csr_mcause_wmask,
    output logic [31:0] o_rvfi_csr_mcause_rdata,
    output logic [31:0] o_rvfi_csr_mcause_wdata,
    output logic [31:0] o_rvfi_csr_mtval_rmask,
    output logic [31:0] o_rvfi_csr_mtval_wmask,
    output logic [31:0] o_rvfi_csr_mtval_rdata,
    output logic [31:0] o_rvfi_csr_mtval_wdata,
    output logic [31:0] o_rvfi_csr_mip_rmask,
    output logic [31:0] o_rvfi_csr_mip_wmask,
    output logic [31:0] o_rvfi_csr_mip_rdata,
    output logic [31:0] o_rvfi_csr_mip_wdata,
    output logic [63:0] o_rvfi_csr_mcycle_rmask,
    output logic [63:0] o_rvfi_csr_mcycle_wmask,
    output logic [63:0] o_rvfi_csr_mcycle_rdata,
    output logic [63:0] o_rvfi_csr_mcycle_wdata,
    output logic [63:0] o_rvfi_csr_minstret_rmask,
    output logic [63:0] o_rvfi_csr_minstret_wmask,
    output logic [63:0] o_rvfi_csr_minstret_rdata,
    output logic [63:0] o_rvfi_csr_minstret_wdata
);

    generate
        if (RVFI_EN != 0) begin : g_on

            // ------------------------------------------- masks for a size

            logic [3:0]  byte_mask;
            logic [31:0] store_data;

            always_comb begin
                unique case (i_mem_size)
                    2'd0:    byte_mask = 4'b0001;
                    2'd1:    byte_mask = 4'b0011;
                    default: byte_mask = 4'b1111;
                endcase
                for (int b = 0; b < 4; b++) begin
                    store_data[8*b+:8] = byte_mask[b] ? i_rs2_data[8*b+:8] : 8'h00;
                end
            end

            // ----------------------------------- CSR fields (rules R1 to W3)

            csr_state_t csr_rmask, csr_wmask, csr_wdata;

            always_comb begin
                // R1 for the 32-bit CSRs, R2 for the counters.
                csr_rmask = '0;
                csr_rmask.mstatus  = '1;
                csr_rmask.misa     = '1;
                csr_rmask.mie      = '1;
                csr_rmask.mtvec    = '1;
                csr_rmask.mscratch = '1;
                csr_rmask.mepc     = '1;
                csr_rmask.mcause   = '1;
                csr_rmask.mtval    = '1;
                csr_rmask.mip      = '1;
                if (i_csr_valid && (i_csr_addr == CSR_MCYCLE || i_csr_addr == CSR_MCYCLEH)) begin
                    csr_rmask.mcycle = '1;
                end
                if (i_csr_valid && (i_csr_addr == CSR_MINSTRET || i_csr_addr == CSR_MINSTRETH)) begin
                    csr_rmask.minstret = '1;
                end

                // W3: nothing is written, unless a case below says so.
                csr_wmask = '0;
                csr_wdata = i_state & csr_rmask;

                // W1
                if (i_csr_valid && i_csr_write) begin
                    unique case (i_csr_addr)
                        CSR_MSTATUS: begin
                            csr_wmask.mstatus = '1;
                            csr_wdata.mstatus = i_csr_wdata;
                        end
                        CSR_MISA: begin
                            csr_wmask.misa = '1;
                            csr_wdata.misa = i_csr_wdata;
                        end
                        CSR_MIE: begin
                            csr_wmask.mie = '1;
                            csr_wdata.mie = i_csr_wdata;
                        end
                        CSR_MTVEC: begin
                            csr_wmask.mtvec = '1;
                            csr_wdata.mtvec = i_csr_wdata;
                        end
                        CSR_MSCRATCH: begin
                            csr_wmask.mscratch = '1;
                            csr_wdata.mscratch = i_csr_wdata;
                        end
                        CSR_MEPC: begin
                            csr_wmask.mepc = '1;
                            csr_wdata.mepc = i_csr_wdata;
                        end
                        CSR_MCAUSE: begin
                            csr_wmask.mcause = '1;
                            csr_wdata.mcause = i_csr_wdata;
                        end
                        CSR_MTVAL: begin
                            csr_wmask.mtval = '1;
                            csr_wdata.mtval = i_csr_wdata;
                        end
                        CSR_MIP: begin
                            csr_wmask.mip = '1;
                            csr_wdata.mip = i_csr_wdata;
                        end
                        CSR_MCYCLE: begin
                            csr_wmask.mcycle[31:0] = '1;
                            csr_wdata.mcycle[31:0] = i_csr_wdata;
                        end
                        CSR_MCYCLEH: begin
                            csr_wmask.mcycle[63:32] = '1;
                            csr_wdata.mcycle[63:32] = i_csr_wdata;
                        end
                        CSR_MINSTRET: begin
                            csr_wmask.minstret[31:0] = '1;
                            csr_wdata.minstret[31:0] = i_csr_wdata;
                        end
                        CSR_MINSTRETH: begin
                            csr_wmask.minstret[63:32] = '1;
                            csr_wdata.minstret[63:32] = i_csr_wdata;
                        end
                        default: ;  // not on the RVFI port
                    endcase
                end

                // W2
                if (i_trap || i_mret) begin
                    csr_wmask.mstatus = '1;
                    csr_wdata.mstatus = i_state_next.mstatus;
                end
                if (i_trap) begin
                    csr_wmask.mepc   = '1;
                    csr_wdata.mepc   = i_state_next.mepc;
                    csr_wmask.mcause = '1;
                    csr_wdata.mcause = i_state_next.mcause;
                    csr_wmask.mtval  = '1;
                    csr_wdata.mtval  = i_state_next.mtval;
                end
            end

            // --------------------------------------- record, MEM to WB

            logic [63:0] order_q;
            logic [31:0] pc_q, next_pc_q, insn_q, rs1_data_q, rs2_data_q, mem_addr_q, store_data_q;
            logic [4:0]  rs1_q, rs2_q, rd_q;
            logic [3:0]  rmask_q, wmask_q;
            logic        trap_q;
            csr_state_t  csr_rmask_q, csr_wmask_q, csr_rdata_q, csr_wdata_q;

            always_ff @(posedge clk) begin
                if (rst) order_q <= '0;
                else if (i_retire) order_q <= order_q + 64'd1;

                if (i_commit) begin
                    pc_q         <= i_pc;
                    next_pc_q    <= i_next_pc;
                    insn_q       <= i_insn;
                    trap_q       <= i_trap;
                    rs1_q        <= i_rs1;
                    rs2_q        <= i_rs2;
                    rd_q         <= i_rd;
                    rs1_data_q   <= i_rs1_data;
                    rs2_data_q   <= i_rs2_data;
                    mem_addr_q   <= (i_load || i_store) ? i_mem_addr : '0;
                    rmask_q      <= i_load ? byte_mask : '0;
                    wmask_q      <= i_store ? byte_mask : '0;
                    store_data_q <= i_store ? store_data : '0;
                    csr_rmask_q  <= csr_rmask;
                    csr_wmask_q  <= csr_wmask;
                    csr_rdata_q  <= i_state & csr_rmask;
                    csr_wdata_q  <= csr_wdata;
                end
            end

            // --------------------------------------------------- packet

            logic [31:0] load_shifted;

            // The memory fields start at the lowest byte accessed (spec 10.2).
            assign load_shifted     = i_load_word >> {mem_addr_q[1:0], 3'b000};

            always_comb begin
                for (int b = 0; b < 4; b++) begin
                    o_rvfi_mem_rdata[8*b+:8] = rmask_q[b] ? load_shifted[8*b+:8] : 8'h00;
                end
            end

            assign o_rvfi_valid     = i_retire;
            assign o_rvfi_order     = order_q;
            assign o_rvfi_insn      = insn_q;
            assign o_rvfi_trap      = trap_q;
            assign o_rvfi_halt      = 1'b0;
            assign o_rvfi_intr      = 1'b0;
            assign o_rvfi_mode      = 2'd3;
            assign o_rvfi_ixl       = 2'd1;
            assign o_rvfi_rs1_addr  = rs1_q;
            assign o_rvfi_rs2_addr  = rs2_q;
            assign o_rvfi_rs1_rdata = rs1_data_q;
            assign o_rvfi_rs2_rdata = rs2_data_q;
            assign o_rvfi_rd_addr   = rd_q;
            assign o_rvfi_rd_wdata  = (rd_q == 5'd0) ? '0 : i_rd_wdata;
            assign o_rvfi_pc_rdata  = pc_q;
            assign o_rvfi_pc_wdata  = next_pc_q;
            assign o_rvfi_mem_addr  = mem_addr_q;
            assign o_rvfi_mem_rmask = rmask_q;
            assign o_rvfi_mem_wmask = wmask_q;
            assign o_rvfi_mem_wdata = store_data_q;

            assign o_rvfi_csr_mstatus_rmask = csr_rmask_q.mstatus;
            assign o_rvfi_csr_mstatus_wmask = csr_wmask_q.mstatus;
            assign o_rvfi_csr_mstatus_rdata = csr_rdata_q.mstatus;
            assign o_rvfi_csr_mstatus_wdata = csr_wdata_q.mstatus;
            assign o_rvfi_csr_misa_rmask = csr_rmask_q.misa;
            assign o_rvfi_csr_misa_wmask = csr_wmask_q.misa;
            assign o_rvfi_csr_misa_rdata = csr_rdata_q.misa;
            assign o_rvfi_csr_misa_wdata = csr_wdata_q.misa;
            assign o_rvfi_csr_mie_rmask = csr_rmask_q.mie;
            assign o_rvfi_csr_mie_wmask = csr_wmask_q.mie;
            assign o_rvfi_csr_mie_rdata = csr_rdata_q.mie;
            assign o_rvfi_csr_mie_wdata = csr_wdata_q.mie;
            assign o_rvfi_csr_mtvec_rmask = csr_rmask_q.mtvec;
            assign o_rvfi_csr_mtvec_wmask = csr_wmask_q.mtvec;
            assign o_rvfi_csr_mtvec_rdata = csr_rdata_q.mtvec;
            assign o_rvfi_csr_mtvec_wdata = csr_wdata_q.mtvec;
            assign o_rvfi_csr_mscratch_rmask = csr_rmask_q.mscratch;
            assign o_rvfi_csr_mscratch_wmask = csr_wmask_q.mscratch;
            assign o_rvfi_csr_mscratch_rdata = csr_rdata_q.mscratch;
            assign o_rvfi_csr_mscratch_wdata = csr_wdata_q.mscratch;
            assign o_rvfi_csr_mepc_rmask = csr_rmask_q.mepc;
            assign o_rvfi_csr_mepc_wmask = csr_wmask_q.mepc;
            assign o_rvfi_csr_mepc_rdata = csr_rdata_q.mepc;
            assign o_rvfi_csr_mepc_wdata = csr_wdata_q.mepc;
            assign o_rvfi_csr_mcause_rmask = csr_rmask_q.mcause;
            assign o_rvfi_csr_mcause_wmask = csr_wmask_q.mcause;
            assign o_rvfi_csr_mcause_rdata = csr_rdata_q.mcause;
            assign o_rvfi_csr_mcause_wdata = csr_wdata_q.mcause;
            assign o_rvfi_csr_mtval_rmask = csr_rmask_q.mtval;
            assign o_rvfi_csr_mtval_wmask = csr_wmask_q.mtval;
            assign o_rvfi_csr_mtval_rdata = csr_rdata_q.mtval;
            assign o_rvfi_csr_mtval_wdata = csr_wdata_q.mtval;
            assign o_rvfi_csr_mip_rmask = csr_rmask_q.mip;
            assign o_rvfi_csr_mip_wmask = csr_wmask_q.mip;
            assign o_rvfi_csr_mip_rdata = csr_rdata_q.mip;
            assign o_rvfi_csr_mip_wdata = csr_wdata_q.mip;
            assign o_rvfi_csr_mcycle_rmask = csr_rmask_q.mcycle;
            assign o_rvfi_csr_mcycle_wmask = csr_wmask_q.mcycle;
            assign o_rvfi_csr_mcycle_rdata = csr_rdata_q.mcycle;
            assign o_rvfi_csr_mcycle_wdata = csr_wdata_q.mcycle;
            assign o_rvfi_csr_minstret_rmask = csr_rmask_q.minstret;
            assign o_rvfi_csr_minstret_wmask = csr_wmask_q.minstret;
            assign o_rvfi_csr_minstret_rdata = csr_rdata_q.minstret;
            assign o_rvfi_csr_minstret_wdata = csr_wdata_q.minstret;

        end else begin : g_off

            assign {
                o_rvfi_valid, o_rvfi_order, o_rvfi_insn, o_rvfi_trap, o_rvfi_halt, o_rvfi_intr,
                o_rvfi_mode, o_rvfi_ixl, o_rvfi_rs1_addr, o_rvfi_rs2_addr, o_rvfi_rs1_rdata,
                o_rvfi_rs2_rdata, o_rvfi_rd_addr, o_rvfi_rd_wdata, o_rvfi_pc_rdata,
                o_rvfi_pc_wdata, o_rvfi_mem_addr, o_rvfi_mem_rmask, o_rvfi_mem_wmask,
                o_rvfi_mem_rdata, o_rvfi_mem_wdata, o_rvfi_csr_mstatus_rmask,
                o_rvfi_csr_mstatus_wmask, o_rvfi_csr_mstatus_rdata, o_rvfi_csr_mstatus_wdata,
                o_rvfi_csr_misa_rmask, o_rvfi_csr_misa_wmask, o_rvfi_csr_misa_rdata,
                o_rvfi_csr_misa_wdata, o_rvfi_csr_mie_rmask, o_rvfi_csr_mie_wmask,
                o_rvfi_csr_mie_rdata, o_rvfi_csr_mie_wdata, o_rvfi_csr_mtvec_rmask,
                o_rvfi_csr_mtvec_wmask, o_rvfi_csr_mtvec_rdata, o_rvfi_csr_mtvec_wdata,
                o_rvfi_csr_mscratch_rmask, o_rvfi_csr_mscratch_wmask, o_rvfi_csr_mscratch_rdata,
                o_rvfi_csr_mscratch_wdata, o_rvfi_csr_mepc_rmask, o_rvfi_csr_mepc_wmask,
                o_rvfi_csr_mepc_rdata, o_rvfi_csr_mepc_wdata, o_rvfi_csr_mcause_rmask,
                o_rvfi_csr_mcause_wmask, o_rvfi_csr_mcause_rdata, o_rvfi_csr_mcause_wdata,
                o_rvfi_csr_mtval_rmask, o_rvfi_csr_mtval_wmask, o_rvfi_csr_mtval_rdata,
                o_rvfi_csr_mtval_wdata, o_rvfi_csr_mip_rmask, o_rvfi_csr_mip_wmask,
                o_rvfi_csr_mip_rdata, o_rvfi_csr_mip_wdata, o_rvfi_csr_mcycle_rmask,
                o_rvfi_csr_mcycle_wmask, o_rvfi_csr_mcycle_rdata, o_rvfi_csr_mcycle_wdata,
                o_rvfi_csr_minstret_rmask, o_rvfi_csr_minstret_wmask, o_rvfi_csr_minstret_rdata,
                o_rvfi_csr_minstret_wdata
            } = '0;

        end
    endgenerate

endmodule

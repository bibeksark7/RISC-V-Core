// The in-order core alone, for a trial compile that measures its clock limit.
// This is not a system: nothing here runs a program.
//
// The core has the parameters of the DE10-Lite build: no RVFI port, and two
// memory regions, RAM and I/O (spec section 2).
//
//   MEMORY = 0  Every input of the core comes from a register and every output
//               goes into one, so each path starts and ends in a register and
//               the result is the limit of the core itself.
//   MEMORY = 1  Block RAM answers both ports one cycle after the request. A
//               path that starts with load data or an instruction then has the
//               delay of the RAM's output, which is much longer than that of a
//               register.
//
// The pins are virtual, and paths between them and the registers do not count.
module core_trial_top #(
    parameter int MEMORY    = 0,
    parameter int RAM_WORDS = 32768
) (
    input  logic        clk,
    input  logic        i_rst,
    input  logic        i_imem_req_ready,
    input  logic        i_imem_rsp_valid,
    input  logic [31:0] i_imem_rsp_data,
    input  logic        i_dmem_req_ready,
    input  logic        i_dmem_rsp_valid,
    input  logic [31:0] i_dmem_rsp_rdata,
    output logic        o_imem_req_valid,
    output logic [31:0] o_imem_req_addr,
    output logic        o_dmem_req_valid,
    output logic [31:0] o_dmem_req_addr,
    output logic        o_dmem_req_we,
    output logic [1:0]  o_dmem_req_size,
    output logic [31:0] o_dmem_req_wdata,
    output logic [3:0]  o_dmem_req_wstrb
);

    logic        rst_q;
    logic        imem_req_valid, imem_req_ready, imem_rsp_valid;
    logic [31:0] imem_req_addr, imem_rsp_data;
    logic        dmem_req_valid, dmem_req_ready, dmem_rsp_valid, dmem_req_we;
    logic [1:0]  dmem_req_size;
    logic [31:0] dmem_req_addr, dmem_req_wdata, dmem_rsp_rdata;
    logic [3:0]  dmem_req_wstrb;

    // The outputs of the core, one cycle later.
    logic        imem_req_valid_q, dmem_req_valid_q, dmem_req_we_q;
    logic [31:0] imem_req_addr_q, dmem_req_addr_q, dmem_req_wdata_q;
    logic [1:0]  dmem_req_size_q;
    logic [3:0]  dmem_req_wstrb_q;

    always_ff @(posedge clk) begin
        rst_q            <= i_rst;
        imem_req_valid_q <= imem_req_valid;
        imem_req_addr_q  <= imem_req_addr;
        dmem_req_valid_q <= dmem_req_valid;
        dmem_req_addr_q  <= dmem_req_addr;
        dmem_req_we_q    <= dmem_req_we;
        dmem_req_size_q  <= dmem_req_size;
        dmem_req_wdata_q <= dmem_req_wdata;
        dmem_req_wstrb_q <= dmem_req_wstrb;
    end

    assign o_imem_req_valid = imem_req_valid_q;
    assign o_imem_req_addr  = imem_req_addr_q;
    assign o_dmem_req_valid = dmem_req_valid_q;
    assign o_dmem_req_addr  = dmem_req_addr_q;
    assign o_dmem_req_we    = dmem_req_we_q;
    assign o_dmem_req_size  = dmem_req_size_q;
    assign o_dmem_req_wdata = dmem_req_wdata_q;
    assign o_dmem_req_wstrb = dmem_req_wstrb_q;

    /* verilator lint_off PINCONNECTEMPTY */
    inorder_core #(
        .RVFI_EN    (0),
        .PMA_REGIONS(2),
        .PMA_BASE   ({32'h1000_0000, 32'h8000_0000}),
        .PMA_SIZE   ({32'h0000_2000, 32'h0002_0000}),
        .PMA_ATTR   ({4'b1011, 4'b0111})
    ) u_core (
        .clk             (clk),
        .rst             (rst_q),
        .o_imem_req_valid(imem_req_valid),
        .i_imem_req_ready(imem_req_ready),
        .o_imem_req_addr (imem_req_addr),
        .i_imem_rsp_valid(imem_rsp_valid),
        .i_imem_rsp_data (imem_rsp_data),
        .i_imem_rsp_err  (1'b0),
        .o_dmem_req_valid(dmem_req_valid),
        .i_dmem_req_ready(dmem_req_ready),
        .o_dmem_req_addr (dmem_req_addr),
        .o_dmem_req_we   (dmem_req_we),
        .o_dmem_req_size (dmem_req_size),
        .o_dmem_req_wdata(dmem_req_wdata),
        .o_dmem_req_wstrb(dmem_req_wstrb),
        .i_dmem_rsp_valid(dmem_rsp_valid),
        .i_dmem_rsp_rdata(dmem_rsp_rdata),
        .i_dmem_rsp_err  (1'b0),
        .i_irq_m_soft    (1'b0),
        .i_irq_m_timer   (1'b0),
        .i_irq_m_ext     (1'b0),
        .i_irq_s_ext     (1'b0),
        .o_rvfi_valid    (),
        .o_rvfi_order    (),
        .o_rvfi_insn     (),
        .o_rvfi_trap     (),
        .o_rvfi_halt     (),
        .o_rvfi_intr     (),
        .o_rvfi_mode     (),
        .o_rvfi_ixl      (),
        .o_rvfi_rs1_addr (),
        .o_rvfi_rs2_addr (),
        .o_rvfi_rs1_rdata(),
        .o_rvfi_rs2_rdata(),
        .o_rvfi_rd_addr  (),
        .o_rvfi_rd_wdata (),
        .o_rvfi_pc_rdata (),
        .o_rvfi_pc_wdata (),
        .o_rvfi_mem_addr (),
        .o_rvfi_mem_rmask(),
        .o_rvfi_mem_wmask(),
        .o_rvfi_mem_rdata(),
        .o_rvfi_mem_wdata(),
        .o_rvfi_csr_mstatus_rmask(),
        .o_rvfi_csr_mstatus_wmask(),
        .o_rvfi_csr_mstatus_rdata(),
        .o_rvfi_csr_mstatus_wdata(),
        .o_rvfi_csr_misa_rmask(),
        .o_rvfi_csr_misa_wmask(),
        .o_rvfi_csr_misa_rdata(),
        .o_rvfi_csr_misa_wdata(),
        .o_rvfi_csr_mie_rmask(),
        .o_rvfi_csr_mie_wmask(),
        .o_rvfi_csr_mie_rdata(),
        .o_rvfi_csr_mie_wdata(),
        .o_rvfi_csr_mtvec_rmask(),
        .o_rvfi_csr_mtvec_wmask(),
        .o_rvfi_csr_mtvec_rdata(),
        .o_rvfi_csr_mtvec_wdata(),
        .o_rvfi_csr_mscratch_rmask(),
        .o_rvfi_csr_mscratch_wmask(),
        .o_rvfi_csr_mscratch_rdata(),
        .o_rvfi_csr_mscratch_wdata(),
        .o_rvfi_csr_mepc_rmask(),
        .o_rvfi_csr_mepc_wmask(),
        .o_rvfi_csr_mepc_rdata(),
        .o_rvfi_csr_mepc_wdata(),
        .o_rvfi_csr_mcause_rmask(),
        .o_rvfi_csr_mcause_wmask(),
        .o_rvfi_csr_mcause_rdata(),
        .o_rvfi_csr_mcause_wdata(),
        .o_rvfi_csr_mtval_rmask(),
        .o_rvfi_csr_mtval_wmask(),
        .o_rvfi_csr_mtval_rdata(),
        .o_rvfi_csr_mtval_wdata(),
        .o_rvfi_csr_mip_rmask(),
        .o_rvfi_csr_mip_wmask(),
        .o_rvfi_csr_mip_rdata(),
        .o_rvfi_csr_mip_wdata(),
        .o_rvfi_csr_mcycle_rmask(),
        .o_rvfi_csr_mcycle_wmask(),
        .o_rvfi_csr_mcycle_rdata(),
        .o_rvfi_csr_mcycle_wdata(),
        .o_rvfi_csr_minstret_rmask(),
        .o_rvfi_csr_minstret_wmask(),
        .o_rvfi_csr_minstret_rdata(),
        .o_rvfi_csr_minstret_wdata()
    );
    /* verilator lint_on PINCONNECTEMPTY */

    generate
        if (MEMORY == 0) begin : g_registers
            always_ff @(posedge clk) begin
                imem_req_ready <= i_imem_req_ready;
                imem_rsp_valid <= i_imem_rsp_valid;
                imem_rsp_data  <= i_imem_rsp_data;
                dmem_req_ready <= i_dmem_req_ready;
                dmem_rsp_valid <= i_dmem_rsp_valid;
                dmem_rsp_rdata <= i_dmem_rsp_rdata;
            end
        end else begin : g_ram
            localparam int ADDR_W = $clog2(RAM_WORDS);

            logic [3:0][7:0]   ram [RAM_WORDS];
            logic [ADDR_W-1:0] imem_word, dmem_word;

            assign imem_req_ready = 1'b1;
            assign dmem_req_ready = 1'b1;
            assign imem_word      = imem_req_addr[ADDR_W+1:2];
            assign dmem_word      = dmem_req_addr[ADDR_W+1:2];

            always_ff @(posedge clk) begin
                imem_rsp_valid <= imem_req_valid && !rst_q;
                dmem_rsp_valid <= dmem_req_valid && !rst_q;
            end

            // One line for each byte: Quartus makes registers of a loop here.
            always_ff @(posedge clk) begin
                if (dmem_req_valid && dmem_req_we) begin
                    if (dmem_req_wstrb[0]) ram[dmem_word][0] <= dmem_req_wdata[7:0];
                    if (dmem_req_wstrb[1]) ram[dmem_word][1] <= dmem_req_wdata[15:8];
                    if (dmem_req_wstrb[2]) ram[dmem_word][2] <= dmem_req_wdata[23:16];
                    if (dmem_req_wstrb[3]) ram[dmem_word][3] <= dmem_req_wdata[31:24];
                end
                dmem_rsp_rdata <= ram[dmem_word];
            end

            always_ff @(posedge clk) imem_rsp_data <= ram[imem_word];

            /* verilator lint_off UNUSEDSIGNAL */
            logic unused;
            /* verilator lint_on UNUSEDSIGNAL */
            assign unused = &{1'b0, i_imem_req_ready, i_imem_rsp_valid, i_imem_rsp_data,
                              i_dmem_req_ready, i_dmem_rsp_valid, i_dmem_rsp_rdata};
        end
    endgenerate

endmodule

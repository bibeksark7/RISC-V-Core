// System on chip: the in-order core, on-chip RAM, a UART and an output register (spec section 2.1).
//
//   o_uart_tx   serial output, 1 when idle
//   o_digits    six hexadecimal digits, the rightmost one in the low bits
//   o_leds      LEDs, 1 = on
//
// Nothing here belongs to one board or vendor. Every unit is always ready and answers in the cycle
// after the request, so at most one data request is in flight at a clock edge, and at most one unit
// answers in a cycle. The core's region table lets only the RAM and the I/O region through, so
// two address bits are enough to select the unit.
//
// The core's RVFI port is not connected here. The testbench reads it inside the core, in a build with
// RVFI_EN = 1.
module soc_top #(
    parameter int RAM_BYTES    = 131072,
    parameter     RAM_INIT     = "",
    parameter int UART_DIVISOR = 22,
    parameter int RVFI_EN      = 0
) (
    input  logic        clk,
    input  logic        rst,
    output logic        o_uart_tx,
    output logic [23:0] o_digits,
    output logic [7:0]  o_leds
);

    logic        imem_req_valid, imem_rsp_valid;
    logic [31:0] imem_req_addr, imem_rsp_data;
    logic        dmem_req_valid, dmem_req_we;
    logic [31:0] dmem_req_addr, dmem_req_wdata;
    logic [3:0]  dmem_req_wstrb;

    logic        ram_select, uart_select, output_select;
    logic        ram_rsp_valid, uart_rsp_valid, output_rsp_valid;
    logic [31:0] ram_rsp_rdata, uart_rsp_rdata, output_rsp_rdata;

    assign ram_select    = dmem_req_valid && dmem_req_addr[31];
    assign uart_select   = dmem_req_valid && !dmem_req_addr[31] && !dmem_req_addr[12];
    assign output_select = dmem_req_valid && !dmem_req_addr[31] && dmem_req_addr[12];

    /* verilator lint_off PINCONNECTEMPTY */
    inorder_core #(
        .RVFI_EN    (RVFI_EN),
        .PMA_REGIONS(2),
        .PMA_BASE   ({32'h1000_0000, 32'h8000_0000}),
        .PMA_SIZE   ({32'h0000_2000, 32'(RAM_BYTES)}),
        .PMA_ATTR   ({4'b1011, 4'b0111})
    ) u_core (
        .clk             (clk),
        .rst             (rst),
        .o_imem_req_valid(imem_req_valid),
        .i_imem_req_ready(1'b1),
        .o_imem_req_addr (imem_req_addr),
        .i_imem_rsp_valid(imem_rsp_valid),
        .i_imem_rsp_data (imem_rsp_data),
        .i_imem_rsp_err  (1'b0),
        .o_dmem_req_valid(dmem_req_valid),
        .i_dmem_req_ready(1'b1),
        .o_dmem_req_addr (dmem_req_addr),
        .o_dmem_req_we   (dmem_req_we),
        .o_dmem_req_size (),
        .o_dmem_req_wdata(dmem_req_wdata),
        .o_dmem_req_wstrb(dmem_req_wstrb),
        .i_dmem_rsp_valid(ram_rsp_valid || uart_rsp_valid || output_rsp_valid),
        .i_dmem_rsp_rdata(ram_rsp_valid ? ram_rsp_rdata : uart_rsp_rdata | output_rsp_rdata),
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

    soc_ram #(
        .RAM_BYTES(RAM_BYTES),
        .RAM_INIT (RAM_INIT)
    ) u_soc_ram (
        .clk             (clk),
        .rst             (rst),
        .i_imem_req_valid(imem_req_valid),
        .i_imem_req_addr (imem_req_addr),
        .o_imem_rsp_valid(imem_rsp_valid),
        .o_imem_rsp_data (imem_rsp_data),
        .i_dmem_req_valid(ram_select),
        .i_dmem_req_addr (dmem_req_addr),
        .i_dmem_req_we   (dmem_req_we),
        .i_dmem_req_wdata(dmem_req_wdata),
        .i_dmem_req_wstrb(dmem_req_wstrb),
        .o_dmem_rsp_valid(ram_rsp_valid),
        .o_dmem_rsp_rdata(ram_rsp_rdata)
    );

    uart #(
        .DIVISOR(UART_DIVISOR)
    ) u_uart (
        .clk        (clk),
        .rst        (rst),
        .i_req_valid(uart_select),
        .i_req_addr (dmem_req_addr[11:0]),
        .i_req_we   (dmem_req_we),
        .i_req_wdata(dmem_req_wdata),
        .i_req_wstrb(dmem_req_wstrb),
        .o_rsp_valid(uart_rsp_valid),
        .o_rsp_rdata(uart_rsp_rdata),
        .o_tx       (o_uart_tx)
    );

    board_output u_board_output (
        .clk        (clk),
        .rst        (rst),
        .i_req_valid(output_select),
        .i_req_addr (dmem_req_addr[11:0]),
        .i_req_we   (dmem_req_we),
        .i_req_wdata(dmem_req_wdata),
        .i_req_wstrb(dmem_req_wstrb),
        .o_rsp_valid(output_rsp_valid),
        .o_rsp_rdata(output_rsp_rdata),
        .o_digits   (o_digits),
        .o_leds     (o_leds)
    );

endmodule

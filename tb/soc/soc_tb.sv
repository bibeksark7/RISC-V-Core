// Simulation top level of the system on chip (spec section 2.1), built with Verilator.
//
// Holds soc_top as it is used on the board, with the program in the file program.hex of the current
// folder. Its outputs are the pins, the requests on the data port, and the core's RVFI port under
// its standard names, read inside the core. With RVFI_EN = 0, as in the FPGA build, the RVFI port is 0.
module soc_tb #(
    parameter int RVFI_EN      = 1,
    parameter int UART_DIVISOR = 22
) (
    input  logic        clk,
    input  logic        rst,
    output logic        uart_tx,
    output logic [23:0] digits,
    output logic [7:0]  leds,
    output logic        dmem_req_valid,
    output logic [31:0] dmem_req_addr,
    output logic        dmem_req_we,
    output logic [31:0] dmem_req_wdata,
    output logic [3:0]  dmem_req_wstrb,
    output logic        rvfi_valid,
    output logic [63:0] rvfi_order,
    output logic [31:0] rvfi_insn,
    output logic        rvfi_trap,
    output logic        rvfi_halt,
    output logic        rvfi_intr,
    output logic [1:0]  rvfi_mode,
    output logic [1:0]  rvfi_ixl,
    output logic [4:0]  rvfi_rs1_addr,
    output logic [4:0]  rvfi_rs2_addr,
    output logic [31:0] rvfi_rs1_rdata,
    output logic [31:0] rvfi_rs2_rdata,
    output logic [4:0]  rvfi_rd_addr,
    output logic [31:0] rvfi_rd_wdata,
    output logic [31:0] rvfi_pc_rdata,
    output logic [31:0] rvfi_pc_wdata,
    output logic [31:0] rvfi_mem_addr,
    output logic [3:0]  rvfi_mem_rmask,
    output logic [3:0]  rvfi_mem_wmask,
    output logic [31:0] rvfi_mem_rdata,
    output logic [31:0] rvfi_mem_wdata,
    output logic [31:0] rvfi_csr_mstatus_rmask,
    output logic [31:0] rvfi_csr_mstatus_wmask,
    output logic [31:0] rvfi_csr_mstatus_rdata,
    output logic [31:0] rvfi_csr_mstatus_wdata,
    output logic [31:0] rvfi_csr_misa_rmask,
    output logic [31:0] rvfi_csr_misa_wmask,
    output logic [31:0] rvfi_csr_misa_rdata,
    output logic [31:0] rvfi_csr_misa_wdata,
    output logic [31:0] rvfi_csr_mie_rmask,
    output logic [31:0] rvfi_csr_mie_wmask,
    output logic [31:0] rvfi_csr_mie_rdata,
    output logic [31:0] rvfi_csr_mie_wdata,
    output logic [31:0] rvfi_csr_mtvec_rmask,
    output logic [31:0] rvfi_csr_mtvec_wmask,
    output logic [31:0] rvfi_csr_mtvec_rdata,
    output logic [31:0] rvfi_csr_mtvec_wdata,
    output logic [31:0] rvfi_csr_mscratch_rmask,
    output logic [31:0] rvfi_csr_mscratch_wmask,
    output logic [31:0] rvfi_csr_mscratch_rdata,
    output logic [31:0] rvfi_csr_mscratch_wdata,
    output logic [31:0] rvfi_csr_mepc_rmask,
    output logic [31:0] rvfi_csr_mepc_wmask,
    output logic [31:0] rvfi_csr_mepc_rdata,
    output logic [31:0] rvfi_csr_mepc_wdata,
    output logic [31:0] rvfi_csr_mcause_rmask,
    output logic [31:0] rvfi_csr_mcause_wmask,
    output logic [31:0] rvfi_csr_mcause_rdata,
    output logic [31:0] rvfi_csr_mcause_wdata,
    output logic [31:0] rvfi_csr_mtval_rmask,
    output logic [31:0] rvfi_csr_mtval_wmask,
    output logic [31:0] rvfi_csr_mtval_rdata,
    output logic [31:0] rvfi_csr_mtval_wdata,
    output logic [31:0] rvfi_csr_mip_rmask,
    output logic [31:0] rvfi_csr_mip_wmask,
    output logic [31:0] rvfi_csr_mip_rdata,
    output logic [31:0] rvfi_csr_mip_wdata,
    output logic [63:0] rvfi_csr_mcycle_rmask,
    output logic [63:0] rvfi_csr_mcycle_wmask,
    output logic [63:0] rvfi_csr_mcycle_rdata,
    output logic [63:0] rvfi_csr_mcycle_wdata,
    output logic [63:0] rvfi_csr_minstret_rmask,
    output logic [63:0] rvfi_csr_minstret_wmask,
    output logic [63:0] rvfi_csr_minstret_rdata,
    output logic [63:0] rvfi_csr_minstret_wdata
);

    soc_top #(
        .RAM_INIT    ("program.hex"),
        .UART_DIVISOR(UART_DIVISOR),
        .RVFI_EN     (RVFI_EN)
    ) u_soc_top (
        .clk      (clk),
        .rst      (rst),
        .o_uart_tx(uart_tx),
        .o_digits (digits),
        .o_leds   (leds)
    );

    assign dmem_req_valid = u_soc_top.dmem_req_valid;
    assign dmem_req_addr  = u_soc_top.dmem_req_addr;
    assign dmem_req_we    = u_soc_top.dmem_req_we;
    assign dmem_req_wdata = u_soc_top.dmem_req_wdata;
    assign dmem_req_wstrb = u_soc_top.dmem_req_wstrb;

    assign rvfi_valid                  = u_soc_top.u_core.o_rvfi_valid;
    assign rvfi_order                  = u_soc_top.u_core.o_rvfi_order;
    assign rvfi_insn                   = u_soc_top.u_core.o_rvfi_insn;
    assign rvfi_trap                   = u_soc_top.u_core.o_rvfi_trap;
    assign rvfi_halt                   = u_soc_top.u_core.o_rvfi_halt;
    assign rvfi_intr                   = u_soc_top.u_core.o_rvfi_intr;
    assign rvfi_mode                   = u_soc_top.u_core.o_rvfi_mode;
    assign rvfi_ixl                    = u_soc_top.u_core.o_rvfi_ixl;
    assign rvfi_rs1_addr               = u_soc_top.u_core.o_rvfi_rs1_addr;
    assign rvfi_rs2_addr               = u_soc_top.u_core.o_rvfi_rs2_addr;
    assign rvfi_rs1_rdata              = u_soc_top.u_core.o_rvfi_rs1_rdata;
    assign rvfi_rs2_rdata              = u_soc_top.u_core.o_rvfi_rs2_rdata;
    assign rvfi_rd_addr                = u_soc_top.u_core.o_rvfi_rd_addr;
    assign rvfi_rd_wdata               = u_soc_top.u_core.o_rvfi_rd_wdata;
    assign rvfi_pc_rdata               = u_soc_top.u_core.o_rvfi_pc_rdata;
    assign rvfi_pc_wdata               = u_soc_top.u_core.o_rvfi_pc_wdata;
    assign rvfi_mem_addr               = u_soc_top.u_core.o_rvfi_mem_addr;
    assign rvfi_mem_rmask              = u_soc_top.u_core.o_rvfi_mem_rmask;
    assign rvfi_mem_wmask              = u_soc_top.u_core.o_rvfi_mem_wmask;
    assign rvfi_mem_rdata              = u_soc_top.u_core.o_rvfi_mem_rdata;
    assign rvfi_mem_wdata              = u_soc_top.u_core.o_rvfi_mem_wdata;
    assign rvfi_csr_mstatus_rmask      = u_soc_top.u_core.o_rvfi_csr_mstatus_rmask;
    assign rvfi_csr_mstatus_wmask      = u_soc_top.u_core.o_rvfi_csr_mstatus_wmask;
    assign rvfi_csr_mstatus_rdata      = u_soc_top.u_core.o_rvfi_csr_mstatus_rdata;
    assign rvfi_csr_mstatus_wdata      = u_soc_top.u_core.o_rvfi_csr_mstatus_wdata;
    assign rvfi_csr_misa_rmask         = u_soc_top.u_core.o_rvfi_csr_misa_rmask;
    assign rvfi_csr_misa_wmask         = u_soc_top.u_core.o_rvfi_csr_misa_wmask;
    assign rvfi_csr_misa_rdata         = u_soc_top.u_core.o_rvfi_csr_misa_rdata;
    assign rvfi_csr_misa_wdata         = u_soc_top.u_core.o_rvfi_csr_misa_wdata;
    assign rvfi_csr_mie_rmask          = u_soc_top.u_core.o_rvfi_csr_mie_rmask;
    assign rvfi_csr_mie_wmask          = u_soc_top.u_core.o_rvfi_csr_mie_wmask;
    assign rvfi_csr_mie_rdata          = u_soc_top.u_core.o_rvfi_csr_mie_rdata;
    assign rvfi_csr_mie_wdata          = u_soc_top.u_core.o_rvfi_csr_mie_wdata;
    assign rvfi_csr_mtvec_rmask        = u_soc_top.u_core.o_rvfi_csr_mtvec_rmask;
    assign rvfi_csr_mtvec_wmask        = u_soc_top.u_core.o_rvfi_csr_mtvec_wmask;
    assign rvfi_csr_mtvec_rdata        = u_soc_top.u_core.o_rvfi_csr_mtvec_rdata;
    assign rvfi_csr_mtvec_wdata        = u_soc_top.u_core.o_rvfi_csr_mtvec_wdata;
    assign rvfi_csr_mscratch_rmask     = u_soc_top.u_core.o_rvfi_csr_mscratch_rmask;
    assign rvfi_csr_mscratch_wmask     = u_soc_top.u_core.o_rvfi_csr_mscratch_wmask;
    assign rvfi_csr_mscratch_rdata     = u_soc_top.u_core.o_rvfi_csr_mscratch_rdata;
    assign rvfi_csr_mscratch_wdata     = u_soc_top.u_core.o_rvfi_csr_mscratch_wdata;
    assign rvfi_csr_mepc_rmask         = u_soc_top.u_core.o_rvfi_csr_mepc_rmask;
    assign rvfi_csr_mepc_wmask         = u_soc_top.u_core.o_rvfi_csr_mepc_wmask;
    assign rvfi_csr_mepc_rdata         = u_soc_top.u_core.o_rvfi_csr_mepc_rdata;
    assign rvfi_csr_mepc_wdata         = u_soc_top.u_core.o_rvfi_csr_mepc_wdata;
    assign rvfi_csr_mcause_rmask       = u_soc_top.u_core.o_rvfi_csr_mcause_rmask;
    assign rvfi_csr_mcause_wmask       = u_soc_top.u_core.o_rvfi_csr_mcause_wmask;
    assign rvfi_csr_mcause_rdata       = u_soc_top.u_core.o_rvfi_csr_mcause_rdata;
    assign rvfi_csr_mcause_wdata       = u_soc_top.u_core.o_rvfi_csr_mcause_wdata;
    assign rvfi_csr_mtval_rmask        = u_soc_top.u_core.o_rvfi_csr_mtval_rmask;
    assign rvfi_csr_mtval_wmask        = u_soc_top.u_core.o_rvfi_csr_mtval_wmask;
    assign rvfi_csr_mtval_rdata        = u_soc_top.u_core.o_rvfi_csr_mtval_rdata;
    assign rvfi_csr_mtval_wdata        = u_soc_top.u_core.o_rvfi_csr_mtval_wdata;
    assign rvfi_csr_mip_rmask          = u_soc_top.u_core.o_rvfi_csr_mip_rmask;
    assign rvfi_csr_mip_wmask          = u_soc_top.u_core.o_rvfi_csr_mip_wmask;
    assign rvfi_csr_mip_rdata          = u_soc_top.u_core.o_rvfi_csr_mip_rdata;
    assign rvfi_csr_mip_wdata          = u_soc_top.u_core.o_rvfi_csr_mip_wdata;
    assign rvfi_csr_mcycle_rmask       = u_soc_top.u_core.o_rvfi_csr_mcycle_rmask;
    assign rvfi_csr_mcycle_wmask       = u_soc_top.u_core.o_rvfi_csr_mcycle_wmask;
    assign rvfi_csr_mcycle_rdata       = u_soc_top.u_core.o_rvfi_csr_mcycle_rdata;
    assign rvfi_csr_mcycle_wdata       = u_soc_top.u_core.o_rvfi_csr_mcycle_wdata;
    assign rvfi_csr_minstret_rmask     = u_soc_top.u_core.o_rvfi_csr_minstret_rmask;
    assign rvfi_csr_minstret_wmask     = u_soc_top.u_core.o_rvfi_csr_minstret_wmask;
    assign rvfi_csr_minstret_rdata     = u_soc_top.u_core.o_rvfi_csr_minstret_rdata;
    assign rvfi_csr_minstret_wdata     = u_soc_top.u_core.o_rvfi_csr_minstret_wdata;

endmodule

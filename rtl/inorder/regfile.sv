// Integer register file: 32 registers of 32 bits, two read ports, one write
// port. Reads are combinational.
//
//   i_rs1_addr, i_rs2_addr   registers to read
//   o_rs1_data, o_rs2_data   their values, in the same cycle
//   i_we, i_rd_addr, i_rd_data   write at the clock edge
//
// A register read in the cycle in which it is written gives the new value
// (write before read, spec section 7.1). x0 reads 0, and writes to it are
// ignored. All registers are 0 after reset (spec section 2).
module regfile (
    input  logic        clk,
    input  logic        rst,
    input  logic [4:0]  i_rs1_addr,
    output logic [31:0] o_rs1_data,
    input  logic [4:0]  i_rs2_addr,
    output logic [31:0] o_rs2_data,
    input  logic        i_we,
    input  logic [4:0]  i_rd_addr,
    input  logic [31:0] i_rd_data
);

    logic [31:1][31:0] regs_q;

    always_comb begin
        if (i_rs1_addr == 5'd0) o_rs1_data = '0;
        else if (i_we && i_rd_addr == i_rs1_addr) o_rs1_data = i_rd_data;
        else o_rs1_data = regs_q[i_rs1_addr];

        if (i_rs2_addr == 5'd0) o_rs2_data = '0;
        else if (i_we && i_rd_addr == i_rs2_addr) o_rs2_data = i_rd_data;
        else o_rs2_data = regs_q[i_rs2_addr];
    end

    always_ff @(posedge clk) begin
        if (rst) regs_q <= '0;
        else if (i_we && i_rd_addr != 5'd0) regs_q[i_rd_addr] <= i_rd_data;
    end

endmodule

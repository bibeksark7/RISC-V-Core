// On-chip RAM with a fetch port and a data port (spec section 2.3).
//
// Both ports are always ready and answer in the cycle after the request, reads and writes
// alike. The fetch port only reads. A fetch of a word in the cycle in which the data port writes
// it gets the old word.
//
//   i_imem_req_*, o_imem_rsp_*   fetch port, as in spec section 3.3 without the ready signal
//   i_dmem_req_*, o_dmem_rsp_*   data port, the same. A write changes the bytes of i_dmem_req_wstrb
//
// Only the address bits that select a word of the RAM are used; the core has checked the others.
// RAM_INIT is a file with one 32-bit word in hexadecimal per line. With an empty name the
// contents are not defined at the start. Reset does not change them.
module soc_ram #(
    parameter int RAM_BYTES = 131072,
    parameter     RAM_INIT  = ""
) (
    input  logic        clk,
    input  logic        rst,

    input  logic        i_imem_req_valid,
    /* verilator lint_off UNUSEDSIGNAL */  // see above
    input  logic [31:0] i_imem_req_addr,
    /* verilator lint_on UNUSEDSIGNAL */
    output logic        o_imem_rsp_valid,
    output logic [31:0] o_imem_rsp_data,

    input  logic        i_dmem_req_valid,
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic [31:0] i_dmem_req_addr,
    /* verilator lint_on UNUSEDSIGNAL */
    input  logic        i_dmem_req_we,
    input  logic [31:0] i_dmem_req_wdata,
    input  logic [3:0]  i_dmem_req_wstrb,
    output logic        o_dmem_rsp_valid,
    output logic [31:0] o_dmem_rsp_rdata
);

    localparam int WORDS  = RAM_BYTES / 4;
    localparam int ADDR_W = $clog2(WORDS);

`ifndef ALTERA_RESERVED_QIS  // Quartus has no $error at elaboration; lint checks its builds
    generate
        if (RAM_BYTES < 8 || RAM_BYTES != 4 << ADDR_W) begin : g_check
            $error("soc_ram: RAM_BYTES must be a power of two");
        end
    endgenerate
`endif

    logic [3:0][7:0]   ram [WORDS];
    logic [ADDR_W-1:0] imem_word, dmem_word;
    logic              imem_rsp_valid_q, dmem_rsp_valid_q;
    logic [31:0]       imem_rsp_data_q, dmem_rsp_rdata_q;

    generate
        if (RAM_INIT != "") begin : g_init
            initial $readmemh(RAM_INIT, ram);
        end
    endgenerate

    assign imem_word = i_imem_req_addr[ADDR_W+1:2];
    assign dmem_word = i_dmem_req_addr[ADDR_W+1:2];

    always_ff @(posedge clk) begin
        if (rst) begin
            imem_rsp_valid_q <= 1'b0;
            dmem_rsp_valid_q <= 1'b0;
        end else begin
            imem_rsp_valid_q <= i_imem_req_valid;
            dmem_rsp_valid_q <= i_dmem_req_valid;
        end
    end

    // Quartus maps this to one dual-port RAM only in this form: one line for each byte instead of
    // a loop, and reads without an enable (decision D-072).
    always_ff @(posedge clk) begin
        if (i_dmem_req_valid && i_dmem_req_we) begin
            if (i_dmem_req_wstrb[0]) ram[dmem_word][0] <= i_dmem_req_wdata[7:0];
            if (i_dmem_req_wstrb[1]) ram[dmem_word][1] <= i_dmem_req_wdata[15:8];
            if (i_dmem_req_wstrb[2]) ram[dmem_word][2] <= i_dmem_req_wdata[23:16];
            if (i_dmem_req_wstrb[3]) ram[dmem_word][3] <= i_dmem_req_wdata[31:24];
        end
        dmem_rsp_rdata_q <= ram[dmem_word];
    end

    always_ff @(posedge clk) imem_rsp_data_q <= ram[imem_word];

    assign o_imem_rsp_valid = imem_rsp_valid_q;
    assign o_imem_rsp_data  = imem_rsp_data_q;
    assign o_dmem_rsp_valid = dmem_rsp_valid_q;
    assign o_dmem_rsp_rdata = dmem_rsp_rdata_q;

endmodule

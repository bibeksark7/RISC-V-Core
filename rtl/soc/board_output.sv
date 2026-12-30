// Output register for the display and the LEDs of a board (spec section 2.5).
//
// One register of 32 bits at offset 0, which is 0 after reset. The port is always ready and
// answers in the cycle after the request. A read returns the register, and 0 at any other offset.
//
//   i_req_*      request; i_req_addr is the address inside the 4 KiB of this unit
//   o_rsp_*      response; o_rsp_rdata is 0 in a cycle without one
//   o_digits     six hexadecimal digits, bits 23:0 of the register
//   o_leds       bits 31:24
module board_output (
    input  logic        clk,
    input  logic        rst,

    input  logic        i_req_valid,
    /* verilator lint_off UNUSEDSIGNAL */  // the two lowest bits: the access is a whole word
    input  logic [11:0] i_req_addr,
    /* verilator lint_on UNUSEDSIGNAL */
    input  logic        i_req_we,
    input  logic [31:0] i_req_wdata,
    input  logic [3:0]  i_req_wstrb,
    output logic        o_rsp_valid,
    output logic [31:0] o_rsp_rdata,

    output logic [23:0] o_digits,
    output logic [7:0]  o_leds
);

    logic [31:0] value_q, rsp_rdata_q;
    logic        rsp_valid_q, selected;

    assign selected = i_req_valid && i_req_addr[11:2] == 10'd0;

    always_ff @(posedge clk) begin
        if (rst) begin
            value_q     <= 32'd0;
            rsp_valid_q <= 1'b0;
            rsp_rdata_q <= 32'd0;
        end else begin
            rsp_valid_q <= i_req_valid;
            rsp_rdata_q <= selected ? value_q : 32'd0;
            if (selected && i_req_we) begin
                for (int b = 0; b < 4; b++) begin
                    if (i_req_wstrb[b]) value_q[8*b+:8] <= i_req_wdata[8*b+:8];
                end
            end
        end
    end

    assign o_rsp_valid = rsp_valid_q;
    assign o_rsp_rdata = rsp_rdata_q;
    assign o_digits    = value_q[23:0];
    assign o_leds      = value_q[31:24];

endmodule

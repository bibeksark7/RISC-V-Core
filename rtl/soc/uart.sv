// UART that only sends, with the registers of a 16550 (spec section 2.4).
//
// The register port is always ready and answers in the cycle after the request. A read returns the
// aligned word that contains the address, and 0 where there is no register. A write acts on
// each byte whose strobe is set, all of them with the DLAB bit from before the write.
//
//   i_req_*      request; i_req_addr is the address inside the 4 KiB of the UART
//   o_rsp_*      response; o_rsp_rdata is 0 in a cycle without one
//   o_tx         serial output, 1 when idle
//
// One bit lasts 16 times the divisor in clock cycles. DIVISOR is the divisor after reset.
module uart #(
    parameter int DIVISOR = 22
) (
    input  logic        clk,
    input  logic        rst,

    input  logic        i_req_valid,
    input  logic        i_req_we,
    // Not used: the two lowest bits of the address, because the access is a whole word, and byte 2,
    // the FIFO control register, which ignores writes.
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic [11:0] i_req_addr,
    input  logic [31:0] i_req_wdata,
    input  logic [3:0]  i_req_wstrb,
    /* verilator lint_on UNUSEDSIGNAL */
    output logic        o_rsp_valid,
    output logic [31:0] o_rsp_rdata,

    output logic        o_tx
);

`ifndef ALTERA_RESERVED_QIS  // Quartus has no $error at elaboration; lint checks its builds
    generate
        if (DIVISOR < 1 || DIVISOR > 65535) begin : g_check
            $error("uart: DIVISOR must be from 1 to 65535");
        end
    endgenerate
`endif

    logic [7:0]  lcr_q;           // line control; bit 7 is DLAB
    logic [15:0] divisor_q;
    logic [7:0]  thr_q;           // the byte that waits
    logic        thr_full_q;

    logic        busy_q;          // a byte is being sent
    logic        tx_q;
    logic [7:0]  shift_q;         // the data bits that are not sent yet, then ones for the stop bit
    logic [3:0]  bits_left_q;     // bits after the one on the line
    logic [19:0] bit_cycles_q;    // length of a bit of this byte, minus 1
    logic [19:0] count_q;         // cycles left of the bit on the line, minus 1

    logic        rsp_valid_q;
    logic [31:0] rsp_rdata_q;

    logic        dlab, low_word, high_word, write_low, bit_done, byte_done, take;
    logic [19:0] bit_cycles;

    assign dlab       = lcr_q[7];
    assign low_word   = i_req_addr[11:2] == 10'd0;
    assign high_word  = i_req_addr[11:2] == 10'd1;
    assign write_low  = i_req_valid && i_req_we && low_word;

    // A divisor of 0 counts as 1.
    assign bit_cycles = {divisor_q == 16'd0 ? 16'd1 : divisor_q, 4'd0} - 20'd1;
    assign bit_done   = busy_q && count_q == 20'd0;
    assign byte_done  = bit_done && bits_left_q == 4'd0;
    assign take       = thr_full_q && (!busy_q || byte_done);

    always_ff @(posedge clk) begin
        if (rst) begin
            lcr_q      <= 8'h03;
            divisor_q  <= 16'(DIVISOR);
            thr_q      <= 8'd0;
            thr_full_q <= 1'b0;
        end else begin
            if (take) thr_full_q <= 1'b0;
            if (write_low) begin
                if (i_req_wstrb[0]) begin
                    if (dlab) begin
                        divisor_q[7:0] <= i_req_wdata[7:0];
                    end else begin
                        thr_q      <= i_req_wdata[7:0];
                        thr_full_q <= 1'b1;
                    end
                end
                if (i_req_wstrb[1] && dlab) divisor_q[15:8] <= i_req_wdata[15:8];
                if (i_req_wstrb[3]) lcr_q <= i_req_wdata[31:24];
            end
        end
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            busy_q       <= 1'b0;
            tx_q         <= 1'b1;
            shift_q      <= '1;
            bits_left_q  <= 4'd0;
            bit_cycles_q <= 20'd0;
            count_q      <= 20'd0;
        end else if (take) begin
            busy_q       <= 1'b1;
            tx_q         <= 1'b0;  // start bit
            shift_q      <= thr_q;
            bits_left_q  <= 4'd9;
            bit_cycles_q <= bit_cycles;
            count_q      <= bit_cycles;
        end else if (byte_done) begin
            busy_q       <= 1'b0;
        end else if (bit_done) begin
            tx_q         <= shift_q[0];
            shift_q      <= {1'b1, shift_q[7:1]};
            bits_left_q  <= bits_left_q - 4'd1;
            count_q      <= bit_cycles_q;
        end else if (busy_q) begin
            count_q      <= count_q - 20'd1;
        end
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            rsp_valid_q <= 1'b0;
            rsp_rdata_q <= 32'd0;
        end else begin
            rsp_valid_q <= i_req_valid;
            rsp_rdata_q <= 32'd0;
            if (i_req_valid && low_word) begin
                rsp_rdata_q <= {lcr_q, 8'h01, dlab ? divisor_q : 16'd0};
            end else if (i_req_valid && high_word) begin
                // Line status: TEMT, THRE.
                rsp_rdata_q[14:13] <= {!thr_full_q && !busy_q, !thr_full_q};
            end
        end
    end

    assign o_rsp_valid = rsp_valid_q;
    assign o_rsp_rdata = rsp_rdata_q;
    assign o_tx        = tx_q;

endmodule

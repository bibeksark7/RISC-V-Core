// The system on chip on the DE10-Lite: pins, clock, reset and display (spec sections 2.5 and 2.6).
//
// The ports have the names of the board's documentation. fpga/de10lite/pins.tcl has their
// locations and says where they come from.
//
//   MAX10_CLK1_50   50 MHz oscillator
//   KEY[0]          push-button, 0 while pressed: reset
//   HEX0 to HEX5    digits, HEX0 is the rightmost one. Bits 0 to 6 are the segments a to g, bit 7 is the
//                   decimal point; 0 = on
//   LEDR            LEDs, 1 = on
//   GPIO[0]         serial output, pin 1 of the 40-pin header
//
// A PLL makes the 40 MHz clock of the system. altpll is a block of the FPGA; simulation and lint
// use the model in tb/models.
module de10lite_top #(
    parameter int RAM_BYTES = 131072,
    parameter     RAM_INIT  = ""
) (
    input  logic       MAX10_CLK1_50,
    input  logic [0:0] KEY,
    output logic [7:0] HEX0,
    output logic [7:0] HEX1,
    output logic [7:0] HEX2,
    output logic [7:0] HEX3,
    output logic [7:0] HEX4,
    output logic [7:0] HEX5,
    output logic [9:0] LEDR,
    output logic [0:0] GPIO
);

    logic        clk, pll_locked;
    logic        key_meta_q, key_q, locked_meta_q, locked_q, rst_q;
    logic [3:0]  release_q;
    logic [23:0] digits;
    logic [7:0]  leds;

    /* verilator lint_off UNUSEDSIGNAL */
    logic [4:0]  pll_clk;  // only output 0 is used
    /* verilator lint_on UNUSEDSIGNAL */

    // 50 MHz * 4 / 5 = 40 MHz.
    altpll #(
        .intended_device_family("MAX 10"),
        .lpm_type              ("altpll"),
        .operation_mode        ("NORMAL"),
        .compensate_clock      ("CLK0"),
        .inclk0_input_frequency(20000),  // period in ps
        .clk0_multiply_by      (4),
        .clk0_divide_by        (5),
        .clk0_duty_cycle       (50),
        .clk0_phase_shift      ("0"),
        .port_clk0             ("PORT_USED"),
        .port_locked           ("PORT_USED"),
        .port_areset           ("PORT_UNUSED"),
        .width_clock           (5)
    ) u_altpll (
        .inclk ({1'b0, MAX10_CLK1_50}),
        .clk   (pll_clk),
        .locked(pll_locked)
    );

    assign clk = pll_clk[0];

    // The button and the lock signal are asynchronous. Each goes through two registers.
    always_ff @(posedge clk) begin
        key_meta_q    <= KEY[0];
        key_q         <= key_meta_q;
        locked_meta_q <= pll_locked;
        locked_q      <= locked_meta_q;
    end

    // Reset ends when both have been 1 for 16 cycles.
    always_ff @(posedge clk) begin
        if (!key_q || !locked_q) begin
            release_q <= 4'd0;
            rst_q     <= 1'b1;
        end else if (release_q != 4'd15) begin
            release_q <= release_q + 4'd1;
            rst_q     <= 1'b1;
        end else begin
            rst_q     <= 1'b0;
        end
    end

    soc_top #(
        .RAM_BYTES(RAM_BYTES),
        .RAM_INIT (RAM_INIT)
    ) u_soc_top (
        .clk      (clk),
        .rst      (rst_q),
        .o_uart_tx(GPIO[0]),
        .o_digits (digits),
        .o_leds   (leds)
    );

    // Segments g to a of a hexadecimal digit, 1 = on.
    function automatic logic [6:0] segments(input logic [3:0] digit);
        case (digit)
            4'h0:    segments = 7'b0111111;
            4'h1:    segments = 7'b0000110;
            4'h2:    segments = 7'b1011011;
            4'h3:    segments = 7'b1001111;
            4'h4:    segments = 7'b1100110;
            4'h5:    segments = 7'b1101101;
            4'h6:    segments = 7'b1111101;
            4'h7:    segments = 7'b0000111;
            4'h8:    segments = 7'b1111111;
            4'h9:    segments = 7'b1101111;
            4'hA:    segments = 7'b1110111;
            4'hB:    segments = 7'b1111100;
            4'hC:    segments = 7'b0111001;
            4'hD:    segments = 7'b1011110;
            4'hE:    segments = 7'b1111001;
            default: segments = 7'b1110001;
        endcase
    endfunction

    // The segments are on at 0. The decimal points stay off.
    assign HEX0 = {1'b1, ~segments(digits[3:0])};
    assign HEX1 = {1'b1, ~segments(digits[7:4])};
    assign HEX2 = {1'b1, ~segments(digits[11:8])};
    assign HEX3 = {1'b1, ~segments(digits[15:12])};
    assign HEX4 = {1'b1, ~segments(digits[19:16])};
    assign HEX5 = {1'b1, ~segments(digits[23:20])};
    assign LEDR = {2'b00, leds};

endmodule

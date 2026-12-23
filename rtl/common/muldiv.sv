// Multiply/divide unit for the M extension (spec section 7.2, decision D-037).
//
// Handshakes: an operation is accepted in a cycle with i_valid && o_ready, and
// its result is taken in a cycle with o_valid && i_ready. The user holds
// i_valid, i_op, i_a and i_b until the operation is accepted; the unit holds
// o_valid and o_result until the result is taken. Results come in the order in
// which the operations were accepted. o_ready depends on i_op and, for a
// multiply, combinationally on i_ready.
//
// i_flush drops every operation in the unit, and one presented in the same
// cycle. A result shown in that cycle is dropped too.
//
// Multiply: one 33 x 33 bit signed product. The result is valid 4 cycles after
// the cycle in which the operation is accepted. The four register stages
// (operands, two product stages, selected half) let synthesis use the
// registers inside DSP blocks. A new multiply can start every cycle; while a
// result waits for i_ready, the whole pipeline waits.
//
// Divide and remainder: restoring division on magnitudes, one bit per cycle.
// The result is valid 33 cycles after the cycle in which the operation is
// accepted: one cycle to set up and 32 to divide, with no early exit. A divide
// starts only when the unit is empty, and nothing else starts until its result
// is taken, which keeps the results in order.
//
// With RISCV_FORMAL_ALTOPS defined, the unit computes riscv-formal's
// alternative operations instead, one cycle after acceptance.
module muldiv
    import core_pkg::*;
(
    input  logic        clk,
    input  logic        rst,
    input  logic        i_flush,
    input  logic        i_valid,
    output logic        o_ready,
    input  muldiv_op_e  i_op,
    input  logic [31:0] i_a,
    input  logic [31:0] i_b,
    output logic        o_valid,
    input  logic        i_ready,
    output logic [31:0] o_result
);

`ifdef RISCV_FORMAL_ALTOPS

    logic        valid_q;
    logic [31:0] result_q, result_d;

    always_comb begin
        unique case (i_op)
            MD_MUL:    result_d = (i_a + i_b) ^ 32'h5876_063e;
            MD_MULH:   result_d = (i_a + i_b) ^ 32'hf658_3fb7;
            MD_MULHSU: result_d = (i_a - i_b) ^ 32'hecfb_e137;
            MD_MULHU:  result_d = (i_a + i_b) ^ 32'h949c_e5e8;
            MD_DIV:    result_d = (i_a - i_b) ^ 32'h7f85_29ec;
            MD_DIVU:   result_d = (i_a - i_b) ^ 32'h10e8_fd70;
            MD_REM:    result_d = (i_a - i_b) ^ 32'h8da6_8fa5;
            default:   result_d = (i_a - i_b) ^ 32'h3138_d0e1;  // MD_REMU
        endcase
    end

    assign o_ready  = !valid_q || i_ready;
    assign o_valid  = valid_q;
    assign o_result = result_q;

    always_ff @(posedge clk) begin
        if (rst || i_flush) valid_q <= 1'b0;
        else if (o_ready) valid_q <= i_valid;

        if (o_ready) result_q <= result_d;
    end

`else

    localparam int MUL_STAGES = 4;

    logic is_div, accept;
    logic mul_ready, div_ready;
    logic div_busy_q;                    // from acceptance until the result is taken

    assign is_div  = i_op[2];
    assign o_ready = is_div ? div_ready : mul_ready;
    assign accept  = i_valid && o_ready && !i_flush;

    // ------------------------------------------------------------ multiply

    logic [MUL_STAGES-1:0] mul_valid_q;
    logic [MUL_STAGES-2:0] mul_high_q;   // the result is bits 63:32
    logic                  mul_advance;
    logic                  a_signed, b_signed;
    logic signed [32:0]    mul_a_q, mul_b_q;
    // Bits 65:64 of the product only repeat its sign.
    /* verilator lint_off UNUSEDSIGNAL */
    logic signed [65:0]    product;
    /* verilator lint_on UNUSEDSIGNAL */
    logic [63:0]           product1_q, product2_q;
    logic [31:0]           mul_result_q;

    assign a_signed    = i_op == MD_MULH || i_op == MD_MULHSU;
    assign b_signed    = i_op == MD_MULH;
    assign product     = mul_a_q * mul_b_q;

    assign mul_advance = !mul_valid_q[MUL_STAGES-1] || i_ready;
    assign mul_ready   = mul_advance && !div_busy_q;

    always_ff @(posedge clk) begin
        if (rst || i_flush) mul_valid_q <= '0;
        else if (mul_advance) mul_valid_q <= {mul_valid_q[MUL_STAGES-2:0], accept && !is_div};

        if (mul_advance) begin
            mul_a_q      <= {a_signed && i_a[31], i_a};
            mul_b_q      <= {b_signed && i_b[31], i_b};
            mul_high_q   <= {mul_high_q[MUL_STAGES-3:0], i_op != MD_MUL};
            product1_q   <= product[63:0];
            product2_q   <= product1_q;
            mul_result_q <= mul_high_q[MUL_STAGES-2] ? product2_q[63:32] : product2_q[31:0];
        end
    end

    // -------------------------------------------------------------- divide

    logic [5:0]  div_count_q;            // quotient bits still to compute
    logic        div_rem_q;              // the result is the remainder
    logic        negate_quotient_q, negate_remainder_q;
    logic [31:0] quotient_q, remainder_q, divisor_q;
    logic        div_done;
    logic        div_signed, a_negative, b_negative;
    logic [32:0] shifted, difference;    // difference[32]: the divisor does not fit
    logic [31:0] div_result;

    assign div_signed = !i_op[0];
    assign a_negative = div_signed && i_a[31];
    assign b_negative = div_signed && i_b[31];

    assign div_ready  = !div_busy_q && mul_valid_q == '0;
    assign div_done   = div_busy_q && div_count_q == '0;

    // quotient_q starts as the dividend: its top bit moves into the remainder
    // and the new quotient bit enters at the bottom.
    assign shifted    = {remainder_q, quotient_q[31]};
    assign difference = shifted - {1'b0, divisor_q};

    always_ff @(posedge clk) begin
        if (rst || i_flush) div_busy_q <= 1'b0;
        else if (accept && is_div) div_busy_q <= 1'b1;
        else if (div_done && i_ready) div_busy_q <= 1'b0;

        if (accept && is_div) begin
            div_count_q        <= 6'd32;
            div_rem_q          <= i_op[1];
            // Division by zero gives a quotient of all ones whatever the sign,
            // which is what the steps below produce, so it is not negated.
            negate_quotient_q  <= (a_negative != b_negative) && i_b != '0;
            negate_remainder_q <= a_negative;
            quotient_q         <= a_negative ? -i_a : i_a;
            divisor_q          <= b_negative ? -i_b : i_b;
            remainder_q        <= '0;
        end else if (div_busy_q && !div_done) begin
            div_count_q <= div_count_q - 6'd1;
            quotient_q  <= {quotient_q[30:0], !difference[32]};
            remainder_q <= difference[32] ? shifted[31:0] : difference[31:0];
        end
    end

    always_comb begin
        if (div_rem_q) div_result = negate_remainder_q ? -remainder_q : remainder_q;
        else div_result = negate_quotient_q ? -quotient_q : quotient_q;
    end

    // -------------------------------------------------------------- result

    // Never both: a divide starts only when no multiply is in the unit, and
    // no multiply starts before the divide's result is taken.
    assign o_valid  = mul_valid_q[MUL_STAGES-1] || div_done;
    assign o_result = div_done ? div_result : mul_result_q;

`endif

endmodule

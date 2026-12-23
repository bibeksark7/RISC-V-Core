// Broken on purpose: infers a latch. The lint warning is turned off so that
// the Yosys check has to find it.
module latch (
    input  logic i_en,
    input  logic i_d,
    output logic o_q
);

    /* verilator lint_off LATCH */
    always_comb begin
        if (i_en) o_q = i_d;
    end
    /* verilator lint_on LATCH */

endmodule

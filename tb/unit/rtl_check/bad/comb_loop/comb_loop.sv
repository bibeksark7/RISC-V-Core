// Broken on purpose: a combinational loop. The lint warning is turned off so
// that the Yosys check has to find it.
/* verilator lint_off UNOPTFLAT */
module comb_loop (
    input  logic i_a,
    output logic o_y
);

    logic x;

    assign x   = ~(x & i_a);
    assign o_y = x;

endmodule

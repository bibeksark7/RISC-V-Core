// Broken on purpose: assigns 8 bits to 4.
module lint_width (
    input  logic [7:0] i_a,
    output logic [3:0] o_y
);

    assign o_y = i_a;

endmodule

// Submodule of style_good.
module style_compare #(
    parameter logic [31:0] BASE = 32'd1
) (
    input  logic [3:0] i_value,
    output logic       o_hit
);

    assign o_hit = 32'(i_value) >= BASE;

endmodule

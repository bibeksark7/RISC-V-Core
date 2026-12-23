// Broken on purpose: simulation-only code. Lint accepts it.
module not_synthesizable (
    input  logic clk,
    input  logic i_d,
    output logic o_q
);

    always_ff @(posedge clk) begin
        o_q <= i_d;
        if ($fopen("x") == 0) o_q <= 1'b0;
    end

endmodule

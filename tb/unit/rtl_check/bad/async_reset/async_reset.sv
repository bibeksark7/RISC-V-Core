// Broken on purpose: an asynchronous reset. Lint accepts it.
module async_reset (
    input  logic clk,
    input  logic rst,
    input  logic i_d,
    output logic o_q
);

    always_ff @(posedge clk or posedge rst) begin
        if (rst) o_q <= 1'b0;
        else o_q <= i_d;
    end

endmodule

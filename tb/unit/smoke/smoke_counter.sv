// Up counter with enable. It exists only to test the unit test build: it is
// not part of the core. Its assertion fails when the counter is enabled at
// LIMIT, which the tests use to show that an assertion failure is reported.
module smoke_counter #(
    parameter int               WIDTH = 4,
    parameter logic [WIDTH-1:0] LIMIT = '1
) (
    input  logic             clk,
    input  logic             rst,
    input  logic             i_enable,
    output logic [WIDTH-1:0] o_count
);

    logic [WIDTH-1:0] count_q;

    always_ff @(posedge clk) begin
        if (rst) count_q <= '0;
        else if (i_enable) count_q <= count_q + 1'b1;
    end

    assign o_count = count_q;

    a_limit :
    assert property (@(posedge clk) disable iff (rst) !(i_enable && count_q == LIMIT))
    else $error("smoke_counter: enabled at LIMIT");

endmodule

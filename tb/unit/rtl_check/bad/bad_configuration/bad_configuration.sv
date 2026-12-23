// Good with its default parameters. WIDTH = 5 is broken on purpose: it gives a
// width warning. So is the macro WITH_LATCH, which adds a latch.
module bad_configuration #(
    parameter int WIDTH = 4
) (
    input  logic             i_en,
    input  logic [WIDTH-1:0] i_d,
    output logic [3:0]       o_q
);

    generate
        if (WIDTH <= 4) begin : g_extend
            assign o_q = i_en ? 4'(i_d) : '0;
        end else begin : g_truncate
            assign o_q = i_en ? i_d : '0;
        end
    endgenerate

`ifdef WITH_LATCH
    /* verilator lint_off UNUSEDSIGNAL */
    logic latched;
    /* verilator lint_on UNUSEDSIGNAL */
    always_latch if (i_en) latched = i_d[0];
`endif

endmodule

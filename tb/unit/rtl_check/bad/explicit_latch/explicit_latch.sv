// Broken on purpose: a latch, stated as one. Lint accepts it.
module explicit_latch (
    input  logic i_en,
    input  logic i_d,
    output logic o_q
);

    always_latch begin
        if (i_en) o_q = i_d;
    end

endmodule

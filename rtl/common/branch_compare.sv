// Branch condition. Combinational. It has its own comparators, so the ALU is
// free to compute while a branch resolves.
//
//   i_op      condition (core_pkg::branch_op_e)
//   i_a, i_b  rs1 and rs2 values
//   o_taken   the condition holds; 0 for an encoding that is not a branch
module branch_compare
    import core_pkg::*;
(
    input  branch_op_e  i_op,
    input  logic [31:0] i_a,
    input  logic [31:0] i_b,
    output logic        o_taken
);

    logic equal, less, less_unsigned;

    assign equal         = i_a == i_b;
    assign less          = $signed(i_a) < $signed(i_b);
    assign less_unsigned = i_a < i_b;

    always_comb begin
        unique case (i_op)
            BR_EQ:   o_taken = equal;
            BR_NE:   o_taken = !equal;
            BR_LT:   o_taken = less;
            BR_GE:   o_taken = !less;
            BR_LTU:  o_taken = less_unsigned;
            BR_GEU:  o_taken = !less_unsigned;
            default: o_taken = 1'b0;
        endcase
    end

endmodule

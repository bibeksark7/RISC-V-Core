// Integer ALU. Combinational.
//
//   i_op      operation (core_pkg::alu_op_e)
//   i_a, i_b  operands; shifts use i_b[4:0]
//   o_result  result
module alu
    import core_pkg::*;
(
    input  alu_op_e     i_op,
    input  logic [31:0] i_a,
    input  logic [31:0] i_b,
    output logic [31:0] o_result
);

    always_comb begin
        unique case (i_op)
            ALU_ADD:  o_result = i_a + i_b;
            ALU_SUB:  o_result = i_a - i_b;
            ALU_SLL:  o_result = i_a << i_b[4:0];
            ALU_SLT:  o_result = {31'b0, $signed(i_a) < $signed(i_b)};
            ALU_SLTU: o_result = {31'b0, i_a < i_b};
            ALU_XOR:  o_result = i_a ^ i_b;
            ALU_SRL:  o_result = i_a >> i_b[4:0];
            ALU_SRA:  o_result = $signed(i_a) >>> i_b[4:0];
            ALU_OR:   o_result = i_a | i_b;
            ALU_AND:  o_result = i_a & i_b;
            default:  o_result = '0;
        endcase
    end

endmodule

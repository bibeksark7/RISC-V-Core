// Assertions SVA-2 (verification plan): the RVFI channel rules of spec
// section 10.2, for any core and any NRET.
//   1. Valid channels are contiguous from channel 0.
//   2. rvfi_order starts at 0 and increases by one from packet to packet,
//      across channels and cycles.
//   3. A trap packet is the youngest valid channel in its cycle.
//   4. A serializing instruction (spec section 8.5) is the only valid channel
//      in its cycle.
// The harness checks rules 1 and 2 as well (rvfi.h), but only here do they
// hold for every simulation that binds this module.
module rvfi_sva #(
    parameter int NRET = 1
) (
    input logic               clk,
    input logic               rst,
    input logic [   NRET-1:0] rvfi_valid,
    input logic [64*NRET-1:0] rvfi_order,
    input logic [32*NRET-1:0] rvfi_insn,
    input logic [   NRET-1:0] rvfi_trap
);

    // CSR accesses, ECALL, EBREAK, MRET, WFI, FENCE and FENCE.I. A trap
    // packet with one of these opcodes is serializing only for ECALL and
    // EBREAK; otherwise the instruction is illegal and does not count as one.
    function automatic logic is_serializing(input logic [31:0] insn, input logic trap);
        return (insn[6:0] == 7'h0F || insn[6:0] == 7'h73) &&
            (!trap || insn == 32'h0000_0073 || insn == 32'h0010_0073);
    endfunction

    logic [NRET-1:0] serializing;
    logic [NRET-1:0] younger_valid;  // a channel above this one is valid
    logic [NRET-1:0] older_valid;    // a channel below this one is valid
    logic [NRET-1:0] order_ok;
    logic [63:0] next_order_q, next_order_d;

    always_comb begin
        next_order_d  = next_order_q;
        order_ok      = '1;
        younger_valid = '0;
        older_valid   = '0;
        serializing   = '0;
        for (int c = 0; c < NRET; c++) begin
            serializing[c] = is_serializing(rvfi_insn[32*c+:32], rvfi_trap[c]);
            for (int k = 0; k < NRET; k++) begin
                if (k > c && rvfi_valid[k]) younger_valid[c] = 1'b1;
                if (k < c && rvfi_valid[k]) older_valid[c] = 1'b1;
            end
            if (rvfi_valid[c]) begin
                order_ok[c]  = rvfi_order[64*c+:64] == next_order_d;
                next_order_d = next_order_d + 64'd1;
            end
        end
    end

    always_ff @(posedge clk) begin
        if (rst) next_order_q <= '0;
        else next_order_q <= next_order_d;
    end

    // valid + 1 has no bit in common with valid only for 0...01...1.
    a_contiguous :
    assert property (@(posedge clk) disable iff (rst) (rvfi_valid & (rvfi_valid + NRET'(1))) == '0)
    else $error("SVA-2: valid channels are not contiguous from channel 0");

    a_order :
    assert property (@(posedge clk) disable iff (rst) &order_ok)
    else $error("SVA-2: rvfi_order does not increase by one");

    a_trap_youngest :
    assert property (@(posedge clk) disable iff (rst) (rvfi_valid & rvfi_trap & younger_valid) == '0)
    else $error("SVA-2: a trap packet is not the youngest in its cycle");

    a_serializing_alone :
    assert property (@(posedge clk) disable iff (rst)
        (rvfi_valid & serializing & (younger_valid | older_valid)) == '0)
    else $error("SVA-2: a serializing instruction does not retire alone");

endmodule

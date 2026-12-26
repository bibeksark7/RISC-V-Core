// Assertions on the control of the in-order pipeline (spec section 7):
//   SVA-4  every data response belongs to the instruction in WB, so no load is
//          dropped after its request and no response has to be discarded;
//   FENCE.I leaves MEM only when every data request has been answered (section
//          7.6). The memory model performs a write when it accepts it, so a
//          program cannot show a FENCE.I that does not wait;
//   the four stall counters divide the cycles in which ID passes no instruction to
//   EX (section 5.2): at most one of them counts in a cycle, and one does in every
//   cycle without such an instruction;
//   EX and MEM never redirect fetch in the same cycle: a trap or another redirect of
//   MEM drops the instruction in EX, so a branch there must not leave.
module inorder_sva (
    input logic clk,
    input logic rst,
    input logic i_dmem_rsp_valid,
    input logic data_accept,  // a data request is accepted
    input logic wb_access,    // a load or store is in WB
    input logic fence_i,      // FENCE.I leaves MEM
    input logic issue,        // an instruction moves from ID to EX
    input logic [3:0] stalls, // the events of mhpmcounter3 to mhpmcounter6
    input logic ex_redirect,  // a taken branch or jump leaves EX
    input logic mem_redirect  // a trap or a serializing instruction restarts fetch
);

    int inflight_q, inflight_d;

    assign inflight_d = inflight_q - (i_dmem_rsp_valid ? 1 : 0) + (data_accept ? 1 : 0);

    always_ff @(posedge clk) begin
        if (rst) inflight_q <= 0;
        else inflight_q <= inflight_d;
    end

    a_response_owner :
    assert property (@(posedge clk) disable iff (rst) i_dmem_rsp_valid |-> wb_access)
    else $error("SVA-4: a data response does not belong to the instruction in WB");

    a_fence_i_waits :
    assert property (@(posedge clk) disable iff (rst) fence_i |-> inflight_d == 0)
    else $error("inorder_sva: FENCE.I did not wait for the data port");

    a_one_stall_cause :
    assert property (@(posedge clk) disable iff (rst) $onehot0(stalls))
    else $error("inorder_sva: one cycle counts as two kinds of stall");

    a_every_stall_counts :
    assert property (@(posedge clk) disable iff (rst) !issue |-> stalls != '0)
    else $error("inorder_sva: a cycle without an instruction counts as no stall");

    a_one_redirect :
    assert property (@(posedge clk) disable iff (rst) !(ex_redirect && mem_redirect))
    else $error("inorder_sva: EX and MEM redirect fetch in the same cycle");

endmodule

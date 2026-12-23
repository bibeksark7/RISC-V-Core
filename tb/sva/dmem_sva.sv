// Assertion MEM-1 (verification plan) on the data port of a core, spec section
// 3.3: a request does not change while it waits, no more than MAX_OUTSTANDING
// requests are in flight, and no response comes without a request. The fetch
// port has its own (fetch_sva.sv).
module dmem_sva #(
    parameter int MAX_OUTSTANDING = 2
) (
    input logic        clk,
    input logic        rst,
    input logic        o_dmem_req_valid,
    input logic        i_dmem_req_ready,
    input logic [31:0] o_dmem_req_addr,
    input logic        o_dmem_req_we,
    input logic [1:0]  o_dmem_req_size,
    input logic [31:0] o_dmem_req_wdata,
    input logic [3:0]  o_dmem_req_wstrb,
    input logic        i_dmem_rsp_valid
);

    int inflight_q, inflight_d;

    always_comb begin
        inflight_d = inflight_q;
        if (i_dmem_rsp_valid) inflight_d = inflight_d - 1;
        if (o_dmem_req_valid && i_dmem_req_ready) inflight_d = inflight_d + 1;
    end

    always_ff @(posedge clk) begin
        if (rst) inflight_q <= 0;
        else inflight_q <= inflight_d;
    end

    a_request_stable :
    assert property (@(posedge clk) disable iff (rst)
        o_dmem_req_valid && !i_dmem_req_ready |=> o_dmem_req_valid && $stable(o_dmem_req_addr) &&
        $stable(o_dmem_req_we) && $stable(o_dmem_req_size) && $stable(o_dmem_req_wdata) &&
        $stable(o_dmem_req_wstrb))
    else $error("MEM-1: a waiting data request was changed or withdrawn");

    a_outstanding :
    assert property (@(posedge clk) disable iff (rst) inflight_d <= MAX_OUTSTANDING)
    else $error("MEM-1: too many data requests in flight");

    a_response_expected :
    assert property (@(posedge clk) disable iff (rst) i_dmem_rsp_valid |-> inflight_q > 0)
    else $error("MEM-1: a data response without a request");

endmodule

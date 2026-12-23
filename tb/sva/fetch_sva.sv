// Assertions on the fetch side of the core (verification plan):
//   MEM-1  the request is stable while it waits, no more than MAX_OUTSTANDING
//          requests are in flight, and no response comes without a request;
//   SVA-4  a response to a request from before a redirect is never passed to
//          decode, neither directly nor later through the buffer.
// They use only the ports of the fetch unit and keep their own record of which
// responses are stale, so an error in the unit's own count cannot hide.
module fetch_sva #(
    parameter int MAX_OUTSTANDING = 2
) (
    input logic        clk,
    input logic        rst,
    input logic        i_redirect,
    /* verilator lint_off UNUSEDSIGNAL */
    input logic [31:0] i_redirect_pc,  // only its alignment is checked
    /* verilator lint_on UNUSEDSIGNAL */
    input logic        o_req_valid,
    input logic        i_req_ready,
    input logic [31:0] o_req_addr,
    input logic        i_rsp_valid,
    input logic        o_valid,
    input logic        i_ready,
    input logic        o_fault
);

    // One bit per request in flight, the oldest in bit 0: its response is
    // stale. One bit more than the limit, so that a violation does not wrap.
    logic [MAX_OUTSTANDING:0] stale_q, stale_d;
    int inflight_q, inflight_d;
    logic kill_q;  // the waiting request is from before a redirect
    int good_q;    // responses kept but not yet taken by decode

    logic accept, good_response, taken;

    assign accept        = o_req_valid && i_req_ready;
    assign good_response = i_rsp_valid && !stale_q[0];
    assign taken         = o_valid && i_ready && !o_fault;

    always_comb begin
        stale_d    = stale_q;
        inflight_d = inflight_q;
        if (i_rsp_valid) begin
            stale_d    = stale_d >> 1;
            inflight_d = inflight_d - 1;
        end
        if (accept) begin
            for (int i = 0; i <= MAX_OUTSTANDING; i++) if (i == inflight_d) stale_d[i] = kill_q;
            inflight_d = inflight_d + 1;
        end
        if (i_redirect) stale_d = '1;
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            stale_q    <= '0;
            inflight_q <= 0;
            kill_q     <= 1'b0;
            good_q     <= 0;
        end else begin
            stale_q    <= stale_d;
            inflight_q <= inflight_d;
            kill_q     <= o_req_valid && !i_req_ready && (i_redirect || kill_q);
            good_q     <= i_redirect ? 0 : good_q + (good_response ? 1 : 0) - (taken ? 1 : 0);
        end
    end

    a_request_stable :
    assert property (@(posedge clk) disable iff (rst)
        o_req_valid && !i_req_ready |=> o_req_valid && $stable(o_req_addr))
    else $error("MEM-1: a waiting fetch request was changed or withdrawn");

    a_outstanding :
    assert property (@(posedge clk) disable iff (rst) inflight_d <= MAX_OUTSTANDING)
    else $error("MEM-1: too many fetch requests in flight");

    a_response_expected :
    assert property (@(posedge clk) disable iff (rst) i_rsp_valid |-> inflight_q > 0)
    else $error("MEM-1: a fetch response without a request");

    a_no_stale_output :
    assert property (@(posedge clk) disable iff (rst)
        o_valid && !o_fault |-> good_q > 0 || good_response)
    else $error("SVA-4: a stale fetch response reached decode");

    a_redirect_aligned :
    assert property (@(posedge clk) disable iff (rst) i_redirect |-> i_redirect_pc[1:0] == 2'b00)
    else $error("fetch_sva: the redirect target is not a multiple of 4");

endmodule

// Instruction fetch: PC, PMA check, requests on the instruction port and the
// response buffer (spec sections 3.3 and 7.1). One instruction per request.
//
// Redirect: in a cycle with i_redirect, fetch restarts at i_redirect_pc (a
// multiple of 4). Everything fetched before is dropped: the buffer, the
// response shown in this cycle and the responses still to come. A redirect may
// come in any cycle.
//
// Instruction port (names as on the core, spec section 3.2): o_req_*, i_req_ready
// and i_rsp_*. A request that is not accepted stays on the bus unchanged, also
// across a redirect. There is no combinational path from the port's inputs to
// o_req_valid or o_req_addr.
//
// Output, to decode: an instruction is taken in a cycle with
// o_valid && i_ready. Instructions come in program order from the last
// redirect target.
//   o_pc      its address
//   o_insn    its word; 0 with o_fault
//   o_fault   instruction access fault: the address is not executable. It was
//             not sent to memory, and nothing follows until a redirect.
// A response is passed to decode in the cycle in which it arrives if the buffer
// is empty. o_valid is 0 in the cycle of a redirect.
module fetch_unit #(
    parameter logic [31:0]                  RESET_PC        = 32'h8000_0000,
    parameter int                           PMA_REGIONS     = 1,
    parameter logic [PMA_REGIONS-1:0][31:0] PMA_BASE        = 32'h8000_0000,
    parameter logic [PMA_REGIONS-1:0][31:0] PMA_SIZE        = 32'h0100_0000,
    parameter logic [PMA_REGIONS-1:0][3:0]  PMA_ATTR        = 4'b0111,
    parameter int                           MAX_OUTSTANDING = 2  // also the buffer depth
) (
    input  logic        clk,
    input  logic        rst,

    input  logic        i_redirect,
    input  logic [31:0] i_redirect_pc,

    output logic        o_req_valid,
    input  logic        i_req_ready,
    output logic [31:0] o_req_addr,
    input  logic        i_rsp_valid,
    input  logic [31:0] i_rsp_data,

    output logic        o_valid,
    input  logic        i_ready,
    output logic [31:0] o_pc,
    output logic [31:0] o_insn,
    output logic        o_fault
);

    localparam int CNT_W = $clog2(MAX_OUTSTANDING + 1);
    localparam logic [CNT_W-1:0] LIMIT = CNT_W'(MAX_OUTSTANDING);

    typedef struct packed {
        logic [31:0] pc;
        logic [31:0] insn;
        logic        fault;
    } entry_t;

    // ------------------------------------------------------------- request

    logic [31:0] pc_q;            // address of the next request
    logic        kill_q;          // the request on the bus is from before a redirect
    logic [31:0] target_q;        // with kill_q: where to continue after it
    logic        stopped_q;       // a fault was reported; wait for a redirect
    logic [CNT_W-1:0] inflight_q, inflight_d;
    logic [CNT_W-1:0] stale_q;    // that many responses, the oldest, are dropped
    logic [CNT_W-1:0] count_q, count_d;  // entries in the buffer
    /* verilator lint_off UNUSEDSIGNAL */
    logic [3:0]  attr;            // only the execute bit matters here
    /* verilator lint_on UNUSEDSIGNAL */
    logic        executable, req_accept, fault_push;
    logic [CNT_W:0] reserved;

    pma_check #(
        .PMA_REGIONS(PMA_REGIONS),
        .PMA_BASE   (PMA_BASE),
        .PMA_SIZE   (PMA_SIZE),
        .PMA_ATTR   (PMA_ATTR)
    ) u_pma_check (
        .i_addr(pc_q),
        .o_attr(attr)
    );

    assign executable  = attr[2];

    // Every request in flight has a place in the buffer reserved. The sum of
    // the two counts only grows when a request is accepted, so a request that
    // waits is never withdrawn.
    assign reserved    = {1'b0, inflight_q} + {1'b0, count_q};
    assign o_req_valid = !rst && executable && reserved < {1'b0, LIMIT};
    assign o_req_addr  = pc_q;
    assign req_accept  = o_req_valid && i_req_ready;

    assign inflight_d  = inflight_q + CNT_W'(req_accept) - CNT_W'(i_rsp_valid);

    always_ff @(posedge clk) begin
        if (rst) begin
            pc_q       <= RESET_PC;
            kill_q     <= 1'b0;
            stopped_q  <= 1'b0;
            inflight_q <= '0;
            stale_q    <= '0;
        end else begin
            inflight_q <= inflight_d;

            if (i_redirect) begin
                stale_q   <= inflight_d;
                stopped_q <= 1'b0;
                if (o_req_valid && !i_req_ready) begin
                    kill_q <= 1'b1;  // pc_q must stay on the bus
                end else begin
                    kill_q <= 1'b0;
                    pc_q   <= i_redirect_pc;
                end
            end else begin
                stale_q <= stale_q + CNT_W'(req_accept && kill_q) -
                    CNT_W'(i_rsp_valid && stale_q != '0);
                if (fault_push) stopped_q <= 1'b1;
                if (req_accept) begin
                    kill_q <= 1'b0;
                    pc_q   <= kill_q ? target_q : pc_q + 32'd4;
                end
            end
        end

        if (i_redirect) target_q <= i_redirect_pc;
    end

    // ----------------------------------------------------- response, buffer

    logic [31:0] rsp_pc_q;        // address of the next response that is kept
    logic        rsp_keep, bypass, push, pop;
    entry_t      new_entry;
    entry_t [MAX_OUTSTANDING-1:0] buf_q, buf_d;  // entry 0 is the oldest

    assign rsp_keep   = i_rsp_valid && stale_q == '0;

    // The fault comes after every instruction before it.
    assign fault_push = !executable && !stopped_q && inflight_q == '0 && count_q < LIMIT;

    assign new_entry.pc    = fault_push ? pc_q : rsp_pc_q;
    assign new_entry.insn  = fault_push ? '0 : i_rsp_data;
    assign new_entry.fault = fault_push;

    assign bypass     = count_q == '0;
    assign o_valid    = (rsp_keep || !bypass) && !i_redirect;
    assign o_pc       = bypass ? rsp_pc_q : buf_q[0].pc;
    assign o_insn     = bypass ? i_rsp_data : buf_q[0].insn;
    assign o_fault    = !bypass && buf_q[0].fault;

    assign pop        = !bypass && i_ready;
    assign push       = (rsp_keep && !(bypass && i_ready)) || fault_push;

    always_comb begin
        buf_d   = buf_q;
        count_d = count_q;
        if (pop) begin
            for (int i = 0; i < MAX_OUTSTANDING - 1; i++) buf_d[i] = buf_q[i+1];
            count_d = count_q - CNT_W'(1);
        end
        if (push) begin
            for (int i = 0; i < MAX_OUTSTANDING; i++) begin
                if (count_d == CNT_W'(i)) buf_d[i] = new_entry;
            end
            count_d = count_d + CNT_W'(1);
        end
        if (i_redirect) count_d = '0;
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            count_q  <= '0;
            rsp_pc_q <= RESET_PC;
        end else begin
            count_q <= count_d;
            if (i_redirect) rsp_pc_q <= i_redirect_pc;
            else if (rsp_keep) rsp_pc_q <= rsp_pc_q + 32'd4;
        end
        buf_q <= buf_d;
    end

endmodule

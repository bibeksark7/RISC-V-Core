// The in-order core for riscv-formal, with free memories on both ports.
//
// ready, responses and data are chosen by the solver in every cycle. The only
// assumption is the protocol of spec section 3.3: no response without a
// request in flight, and none in the cycle in which the request is accepted.
// Two reads of one address may return different data, which allows more than any real
// memory does. No bus errors and no interrupts (spec sections 2 and 3.2).
//
// RISCV_FORMAL_FAIRNESS (liveness and hang checks): a request waits at most one
// cycle for ready, and a response comes at most two cycles after the request
// is accepted or after the response before it.
//
// FORMAL_PATHS (cover check): cover statements for what the memories can do and
// for the slow path that gives the smallest depth of every check (spec 12.1).
`ifdef FORMAL_PATHS
`define FORMAL_SEEN
`endif
`ifdef FORMAL_REACH_CYCLE
`define FORMAL_SEEN
`endif

module rvfi_wrapper (
    input wire clock,
    input wire reset,
    `RVFI_OUTPUTS
);

    (* keep *) `rvformal_rand_reg imem_req_ready;
    (* keep *) `rvformal_rand_reg imem_rsp_valid;
    (* keep *) `rvformal_rand_reg [31:0] imem_rsp_data;
    (* keep *) `rvformal_rand_reg dmem_req_ready;
    (* keep *) `rvformal_rand_reg dmem_rsp_valid;
    (* keep *) `rvformal_rand_reg [31:0] dmem_rsp_rdata;

    (* keep *) wire        imem_req_valid;
    (* keep *) wire [31:0] imem_req_addr;
    (* keep *) wire        dmem_req_valid;
    (* keep *) wire [31:0] dmem_req_addr;
    (* keep *) wire        dmem_req_we;
    (* keep *) wire [ 1:0] dmem_req_size;
    (* keep *) wire [31:0] dmem_req_wdata;
    (* keep *) wire [ 3:0] dmem_req_wstrb;

    // ---------------------------------------------------------- the core

`define CONN(name) .o_rvfi_``name(rvfi_``name)
`define CSR_CONN(name) `CONN(csr_``name``_rmask), `CONN(csr_``name``_wmask), \
    `CONN(csr_``name``_rdata), `CONN(csr_``name``_wdata)

    inorder_core u_core (
        .clk             (clock),
        .rst             (reset),
        .o_imem_req_valid(imem_req_valid),
        .i_imem_req_ready(imem_req_ready),
        .o_imem_req_addr (imem_req_addr),
        .i_imem_rsp_valid(imem_rsp_valid),
        .i_imem_rsp_data (imem_rsp_data),
        .i_imem_rsp_err  (1'b0),
        .o_dmem_req_valid(dmem_req_valid),
        .i_dmem_req_ready(dmem_req_ready),
        .o_dmem_req_addr (dmem_req_addr),
        .o_dmem_req_we   (dmem_req_we),
        .o_dmem_req_size (dmem_req_size),
        .o_dmem_req_wdata(dmem_req_wdata),
        .o_dmem_req_wstrb(dmem_req_wstrb),
        .i_dmem_rsp_valid(dmem_rsp_valid),
        .i_dmem_rsp_rdata(dmem_rsp_rdata),
        .i_dmem_rsp_err  (1'b0),
        .i_irq_m_soft    (1'b0),
        .i_irq_m_timer   (1'b0),
        .i_irq_m_ext     (1'b0),
        .i_irq_s_ext     (1'b0),
        `CONN(valid), `CONN(order), `CONN(insn), `CONN(trap), `CONN(halt), `CONN(intr),
        `CONN(mode), `CONN(ixl), `CONN(rs1_addr), `CONN(rs2_addr), `CONN(rs1_rdata),
        `CONN(rs2_rdata), `CONN(rd_addr), `CONN(rd_wdata), `CONN(pc_rdata), `CONN(pc_wdata),
        `CONN(mem_addr), `CONN(mem_rmask), `CONN(mem_wmask), `CONN(mem_rdata), `CONN(mem_wdata),
        `CSR_CONN(mstatus), `CSR_CONN(misa), `CSR_CONN(mie), `CSR_CONN(mtvec),
        `CSR_CONN(mscratch), `CSR_CONN(mepc), `CSR_CONN(mcause), `CSR_CONN(mtval),
        `CSR_CONN(mip), `CSR_CONN(mcycle), `CSR_CONN(minstret)
    );

    // ---------------------------------------------------------- protocol

    reg [1:0] imem_inflight, dmem_inflight;  // at the start of the cycle

    wire imem_accept = imem_req_valid && imem_req_ready;
    wire dmem_accept = dmem_req_valid && dmem_req_ready;

    always @(posedge clock) begin
        if (reset) begin
            imem_inflight <= 0;
            dmem_inflight <= 0;
        end else begin
            imem_inflight <= imem_inflight + imem_accept - imem_rsp_valid;
            dmem_inflight <= dmem_inflight + dmem_accept - dmem_rsp_valid;
        end
    end

    always @* begin
        if (!reset) begin
            assume (!imem_rsp_valid || imem_inflight != 0);
            assume (!dmem_rsp_valid || dmem_inflight != 0);
        end
    end

    // The request, or the oldest response, was already waited for in the cycle
    // before this one.
    reg imem_stalled, imem_late, dmem_stalled, dmem_late;

    always @(posedge clock) begin
        imem_stalled <= !reset && imem_req_valid && !imem_req_ready;
        imem_late    <= !reset && imem_inflight != 0 && !imem_rsp_valid;
        dmem_stalled <= !reset && dmem_req_valid && !dmem_req_ready;
        dmem_late    <= !reset && dmem_inflight != 0 && !dmem_rsp_valid;
    end

`ifdef RISCV_FORMAL_FAIRNESS
    always @* begin
        if (!reset) begin
            assume (!(imem_stalled && imem_req_valid && !imem_req_ready));
            assume (!(imem_late && imem_inflight != 0 && !imem_rsp_valid));
            assume (!(dmem_stalled && dmem_req_valid && !dmem_req_ready));
            assume (!(dmem_late && dmem_inflight != 0 && !dmem_rsp_valid));
        end
    end
`endif

    // -------------------------------------------------------- slow paths

`ifdef FORMAL_SEEN
    // Seen since reset:
    reg [7:0] seen;
    reg [31:0] next_fetch;
    reg [4:0] load_rd;  // register of the load that retired last; 0 if it was no load

    wire is_load = rvfi_mem_rmask != 0;
    wire uses_load = load_rd != 0 && (rvfi_rs1_addr == load_rd || rvfi_rs2_addr == load_rd);

    wire [7:0] now = {
        rvfi_valid && uses_load,                                 // load, then its user
        imem_accept && imem_req_addr != next_fetch && imem_inflight != 0,  // stale response
        dmem_inflight == 2,
        dmem_late && dmem_rsp_valid,
        dmem_stalled && dmem_accept,
        imem_inflight == 2,
        imem_late && imem_rsp_valid,
        imem_stalled && imem_accept
    };

    always @(posedge clock) begin
        if (reset) begin
            seen       <= 0;
            next_fetch <= 32'h8000_0000;
            load_rd    <= 0;
        end else begin
            seen <= seen | now;
            if (imem_accept) next_fetch <= imem_req_addr + 4;
            if (rvfi_valid) load_rd <= is_load ? rvfi_rd_addr : 0;
        end
    end

`ifdef FORMAL_REACH_CYCLE
    reg [7:0] cycle = 0;
    always @(posedge clock) cycle <= cycle + 1;
    always @* if (cycle == `FORMAL_REACH_CYCLE) assume (seen == 8'hFF);
`endif

`ifdef FORMAL_PATHS
    always @* begin
        if (!reset) begin
            imem_stall_seen : cover (now[0]);
            imem_late_seen : cover (now[1]);
            imem_two_seen : cover (now[2]);
            dmem_stall_seen : cover (now[3]);
            dmem_late_seen : cover (now[4]);
            dmem_two_seen : cover (now[5]);
            stale_response_seen : cover (now[6]);
            load_user_seen : cover (now[7]);
            // Every one of them, and then an instruction that retires.
            slow_path_seen : cover (seen == 8'hFF && rvfi_valid);
        end
    end
`endif
`endif

endmodule

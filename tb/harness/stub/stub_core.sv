// Stub core for testing the harness (verification plan INF-1 to INF-8).
//
// Has the core's port list (spec section 3.2 and 10.1) but executes nothing:
// it replays a fixed sequence of retirement records, produced from a test
// program by tb/harness/stub/make_seq.py and loaded from +stub_seq=<file>
// with $readmemh. For every record it really uses the memory ports, so the
// ELF loader, the memory models and HTIF are exercised end to end:
//   1. fetch the block holding the record's PC on the instruction port and
//      report the fetched word as rvfi_insn;
//   2. for a load, read the data port and report the returned bytes as
//      rvfi_mem_rdata;
//   3. retire the record on RVFI; with NRET = 2, a record flagged "group"
//      retires in channel 1 together with the record before it;
//   4. for a store, write the data port after retirement (stores reach the
//      port only after they commit, as on the out-of-order core, spec section
//      6). With +stub_late_store the order is reversed: the store is written
//      first and retires after its response, as on the in-order core, which
//      writes from MEM and reports from WB.
// One request is outstanding per port at a time. After the last record the
// stub stays idle (a sequence without an exit therefore times out).
//
// Record format: 96 words of 32 bits.
//   0 pc_rdata
//   1 flags: [4:0] rd, [9:5] rs1, [14:10] rs2, [16:15] memory op (0 none,
//     1 load, 2 store), [18:17] size, [19] group with the previous record,
//     [20] trap, [31] record valid (0 ends the sequence)
//   2 rd_wdata   3 pc_wdata   4 mem_addr   5 store data (low bits)
//   6 rs1_rdata  7 rs2_rdata
//   8 to 95: the RVFI CSR fields, copied to the port as they are. CSR i (in
//     port order: mstatus, misa, mie, mtvec, mscratch, mepc, mcause, mtval,
//     mip, mcycle, minstret), part j (0 rmask, 1 wmask, 2 rdata, 3 wdata) is
//     the 64-bit value in words 8+8i+2j (low) and 8+8i+2j+1 (high).
//
// +stub_fault=<name> breaks the output on purpose, to show that the harness
// stream checks and the trace comparison catch it:
//   order_skip   the packet with order 3 reports order 4
//   channel_gap  (NRET = 2) the first single packet from order 4 on retires
//                in channel 1 with channel 0 empty
//   rd_flip      the packet with order 2 reports rd_wdata with bit 0 flipped
//   lose_exit    (with +stub_late_store) the last record, the exit store, is
//                written but never retires
//
// +stub_inject=<field> +stub_inject_order=<n> +stub_inject_xor=<hex> flips
// the bits <hex> of one RVFI field in the packet with order <n>, to show that
// the lockstep checker catches it (verification plan INF-5). Fields: 0 insn,
// 1 trap, 2 rd_addr, 3 rd_wdata, 4 pc_rdata, 5 pc_wdata, 6 mem_addr,
// 7 mem_rmask, 8 mem_wmask, 9 mem_rdata, 10 mem_wdata, 11 rs1_rdata, 12 rs2_rdata, and
// 16+4i+j for CSR i, part j (numbered as in the record format).
//
// Testbench only: not synthesizable ($readmemh from a plusarg path).
module stub_core #(
    parameter int NRET        = 1,
    parameter int FETCH_WIDTH = 1,
    parameter int SEQ_MAX     = 1024,
    // Accepted so that the stub can stand for a core with a PMA table; the
    // stub has no table and ignores it.
    /* verilator lint_off UNUSEDPARAM */
    parameter logic [0:0][31:0] PMA_SIZE = 32'h0100_0000
    /* verilator lint_on UNUSEDPARAM */
) (
    input  logic                      clk,
    input  logic                      rst,
    output logic                      o_imem_req_valid,
    input  logic                      i_imem_req_ready,
    output logic [31:0]               o_imem_req_addr,
    input  logic                      i_imem_rsp_valid,
    input  logic [32*FETCH_WIDTH-1:0] i_imem_rsp_data,
    input  logic                      i_imem_rsp_err,
    output logic                      o_dmem_req_valid,
    input  logic                      i_dmem_req_ready,
    output logic [31:0]               o_dmem_req_addr,
    output logic                      o_dmem_req_we,
    output logic [1:0]                o_dmem_req_size,
    output logic [31:0]               o_dmem_req_wdata,
    output logic [3:0]                o_dmem_req_wstrb,
    input  logic                      i_dmem_rsp_valid,
    input  logic [31:0]               i_dmem_rsp_rdata,
    input  logic                      i_dmem_rsp_err,
    input  logic                      i_irq_m_soft,
    input  logic                      i_irq_m_timer,
    input  logic                      i_irq_m_ext,
    input  logic                      i_irq_s_ext,
    output logic [NRET-1:0] o_rvfi_valid,
    output logic [64*NRET-1:0] o_rvfi_order,
    output logic [32*NRET-1:0] o_rvfi_insn,
    output logic [NRET-1:0] o_rvfi_trap,
    output logic [NRET-1:0] o_rvfi_halt,
    output logic [NRET-1:0] o_rvfi_intr,
    output logic [2*NRET-1:0] o_rvfi_mode,
    output logic [2*NRET-1:0] o_rvfi_ixl,
    output logic [5*NRET-1:0] o_rvfi_rs1_addr,
    output logic [5*NRET-1:0] o_rvfi_rs2_addr,
    output logic [32*NRET-1:0] o_rvfi_rs1_rdata,
    output logic [32*NRET-1:0] o_rvfi_rs2_rdata,
    output logic [5*NRET-1:0] o_rvfi_rd_addr,
    output logic [32*NRET-1:0] o_rvfi_rd_wdata,
    output logic [32*NRET-1:0] o_rvfi_pc_rdata,
    output logic [32*NRET-1:0] o_rvfi_pc_wdata,
    output logic [32*NRET-1:0] o_rvfi_mem_addr,
    output logic [4*NRET-1:0] o_rvfi_mem_rmask,
    output logic [4*NRET-1:0] o_rvfi_mem_wmask,
    output logic [32*NRET-1:0] o_rvfi_mem_rdata,
    output logic [32*NRET-1:0] o_rvfi_mem_wdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mstatus_rmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mstatus_wmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mstatus_rdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mstatus_wdata,
    output logic [32*NRET-1:0] o_rvfi_csr_misa_rmask,
    output logic [32*NRET-1:0] o_rvfi_csr_misa_wmask,
    output logic [32*NRET-1:0] o_rvfi_csr_misa_rdata,
    output logic [32*NRET-1:0] o_rvfi_csr_misa_wdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mie_rmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mie_wmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mie_rdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mie_wdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mtvec_rmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mtvec_wmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mtvec_rdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mtvec_wdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mscratch_rmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mscratch_wmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mscratch_rdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mscratch_wdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mepc_rmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mepc_wmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mepc_rdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mepc_wdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mcause_rmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mcause_wmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mcause_rdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mcause_wdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mtval_rmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mtval_wmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mtval_rdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mtval_wdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mip_rmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mip_wmask,
    output logic [32*NRET-1:0] o_rvfi_csr_mip_rdata,
    output logic [32*NRET-1:0] o_rvfi_csr_mip_wdata,
    output logic [64*NRET-1:0] o_rvfi_csr_mcycle_rmask,
    output logic [64*NRET-1:0] o_rvfi_csr_mcycle_wmask,
    output logic [64*NRET-1:0] o_rvfi_csr_mcycle_rdata,
    output logic [64*NRET-1:0] o_rvfi_csr_mcycle_wdata,
    output logic [64*NRET-1:0] o_rvfi_csr_minstret_rmask,
    output logic [64*NRET-1:0] o_rvfi_csr_minstret_wmask,
    output logic [64*NRET-1:0] o_rvfi_csr_minstret_rdata,
    output logic [64*NRET-1:0] o_rvfi_csr_minstret_wdata
);

    localparam int ENTRY_WORDS = 96;
    localparam int NUM_CSRS = 11;
    localparam int CSR_WORD0 = 8;
    localparam int SEL_W = (FETCH_WIDTH > 1) ? $clog2(FETCH_WIDTH) : 1;
    localparam logic [31:0] BLOCK_MASK = ~(32'(FETCH_WIDTH * 4) - 32'd1);
    localparam logic [1:0] OP_LOAD = 2'd1, OP_STORE = 2'd2;
    localparam int FAULT_NONE = 0, FAULT_ORDER_SKIP = 1, FAULT_CHANNEL_GAP = 2, FAULT_RD_FLIP = 3;
    localparam int FAULT_LOSE_EXIT = 4;

    typedef enum logic [2:0] {
        S_FETCH_REQ,
        S_FETCH_WAIT,
        S_LOAD_REQ,
        S_LOAD_WAIT,
        S_COMPLETE,
        S_STORE_REQ,
        S_STORE_WAIT,
        S_DONE
    } state_e;

    typedef struct packed {
        logic [63:0] order;
        logic [31:0] insn;
        logic        trap;
        logic [4:0]  rs1_addr;
        logic [4:0]  rs2_addr;
        logic [4:0]  rd_addr;
        logic [31:0] rs1_rdata;
        logic [31:0] rs2_rdata;
        logic [31:0] rd_wdata;
        logic [31:0] pc_rdata;
        logic [31:0] pc_wdata;
        logic [31:0] mem_addr;
        logic [3:0]  mem_rmask;
        logic [3:0]  mem_wmask;
        logic [31:0] mem_rdata;
        logic [31:0] mem_wdata;
        logic [NUM_CSRS-1:0][3:0][63:0] csr;
    } pkt_t;

    // ------------------------------------------------------------ sequence

    logic [31:0] seq_mem[SEQ_MAX*ENTRY_WORDS];
    int          fault_sel;
    logic        late_store;
    int          inject_field;
    logic [63:0] inject_order;
    logic [63:0] inject_xor;

    initial begin : load_seq
        string path;
        string fault;
        for (int i = 0; i < SEQ_MAX * ENTRY_WORDS; i++) seq_mem[i] = '0;
        fault_sel    = FAULT_NONE;
        late_store   = $test$plusargs("stub_late_store") != 0;
        inject_field = -1;
        inject_order = '0;
        inject_xor   = '0;
        if ($value$plusargs("stub_seq=%s", path) == 0) $fatal(1, "stub_core: +stub_seq=<file> is required");
        if ($value$plusargs("stub_inject=%d", inject_field) != 0) begin
            if ($value$plusargs("stub_inject_order=%d", inject_order) == 0 ||
                $value$plusargs("stub_inject_xor=%h", inject_xor) == 0)
                $fatal(1, "stub_core: +stub_inject needs +stub_inject_order and +stub_inject_xor");
        end
        $readmemh(path, seq_mem);
        if ($value$plusargs("stub_fault=%s", fault) != 0) begin
            if (fault == "order_skip") fault_sel = FAULT_ORDER_SKIP;
            else if (fault == "channel_gap") fault_sel = FAULT_CHANNEL_GAP;
            else if (fault == "rd_flip") fault_sel = FAULT_RD_FLIP;
            else if (fault == "lose_exit") fault_sel = FAULT_LOSE_EXIT;
            else $fatal(1, "stub_core: unknown +stub_fault=%s", fault);
        end
    end

    function automatic logic [31:0] rec(input logic [31:0] idx, input int word);
        if (idx >= 32'(SEQ_MAX)) return '0;
        return seq_mem[idx*ENTRY_WORDS+32'(word)];
    endfunction

    function automatic logic [3:0] size_mask(input logic [1:0] size);
        case (size)
            2'd0:    return 4'b0001;
            2'd1:    return 4'b0011;
            default: return 4'b1111;
        endcase
    endfunction

    function automatic logic [31:0] byte_bits(input logic [3:0] mask);
        return {{8{mask[3]}}, {8{mask[2]}}, {8{mask[1]}}, {8{mask[0]}}};
    endfunction

    // ------------------------------------------------------------- state

    state_e      state_q;
    logic [31:0] idx_q;
    logic [31:0] insn_q;
    logic [31:0] load_rdata_q;
    logic [63:0] order_q;
    logic        buf_valid_q;
    pkt_t        slot0_q;
    logic        gap_done_q;
    logic [NRET-1:0] out_valid_q;
    pkt_t        out_q[NRET];

    // Current record.
    logic [31:0] cur_pc, cur_flags, cur_mem_addr, cur_store_data, next_flags;
    logic [1:0]  cur_op, cur_size;
    logic [3:0]  cur_mask;
    logic        cur_valid, next_valid, next_group;
    pkt_t        cur_pkt;

    always_comb begin
        cur_pc         = rec(idx_q, 0);
        cur_flags      = rec(idx_q, 1);
        cur_mem_addr   = rec(idx_q, 4);
        cur_store_data = rec(idx_q, 5);
        cur_op         = cur_flags[16:15];
        cur_size       = cur_flags[18:17];
        cur_mask       = size_mask(cur_size);
        cur_valid      = cur_flags[31];
        next_flags     = rec(idx_q + 32'd1, 1);
        next_valid     = next_flags[31];
        next_group     = next_flags[19];

        cur_pkt           = '0;
        // A word whose low bits are not 11 is a 16-bit encoding (spec 1.1).
        cur_pkt.insn      = (insn_q[1:0] == 2'b11) ? insn_q : {16'd0, insn_q[15:0]};
        cur_pkt.trap      = cur_flags[20];
        cur_pkt.rd_addr   = cur_flags[4:0];
        cur_pkt.rs1_addr  = cur_flags[9:5];
        cur_pkt.rs2_addr  = cur_flags[14:10];
        cur_pkt.rd_wdata  = rec(idx_q, 2);
        cur_pkt.pc_rdata  = cur_pc;
        cur_pkt.pc_wdata  = rec(idx_q, 3);
        cur_pkt.rs1_rdata = rec(idx_q, 6);
        cur_pkt.rs2_rdata = rec(idx_q, 7);
        for (int i = 0; i < NUM_CSRS; i++) begin
            for (int j = 0; j < 4; j++) begin
                cur_pkt.csr[i][j] = {rec(idx_q, CSR_WORD0 + 8 * i + 2 * j + 1), rec(idx_q, CSR_WORD0 + 8 * i + 2 * j)};
            end
        end
        if (cur_op == OP_LOAD) begin
            cur_pkt.mem_addr  = cur_mem_addr;
            cur_pkt.mem_rmask = cur_mask;
            cur_pkt.mem_rdata = load_rdata_q;
        end else if (cur_op == OP_STORE) begin
            cur_pkt.mem_addr  = cur_mem_addr;
            cur_pkt.mem_wmask = cur_mask;
            cur_pkt.mem_wdata = cur_store_data & byte_bits(cur_mask);
        end
    end

    // ------------------------------------------------------- memory ports

    always_comb begin
        o_imem_req_valid = (state_q == S_FETCH_REQ) && cur_valid;
        o_imem_req_addr  = cur_pc & BLOCK_MASK;

        o_dmem_req_valid = (state_q == S_LOAD_REQ) || (state_q == S_STORE_REQ);
        o_dmem_req_addr  = cur_mem_addr;
        o_dmem_req_we    = (state_q == S_STORE_REQ);
        o_dmem_req_size  = cur_size;
        o_dmem_req_wdata = '0;
        o_dmem_req_wstrb = '0;
        if (state_q == S_STORE_REQ) begin
            o_dmem_req_wdata = cur_store_data << (8 * cur_mem_addr[1:0]);
            o_dmem_req_wstrb = cur_mask << cur_mem_addr[1:0];
        end
    end

    logic [31:0] fetched_word;
    always_comb begin
        if (FETCH_WIDTH > 1) fetched_word = i_imem_rsp_data[32*int'(cur_pc[2+:SEL_W])+:32];
        else fetched_word = i_imem_rsp_data[31:0];
    end

    // ----------------------------------------------------------- retire

    logic            pair, emit;
    logic [NRET-1:0] out_valid_d;
    pkt_t            out_d[NRET];
    logic [63:0]     order_d;
    logic            gap_done_d;

    function automatic pkt_t with_faults(input pkt_t p, input logic [63:0] order, input int fault);
        pkt_t r;
        r       = p;
        r.order = order;
        if (fault == FAULT_ORDER_SKIP && order == 64'd3) r.order = 64'd4;
        if (fault == FAULT_RD_FLIP && order == 64'd2) r.rd_wdata = p.rd_wdata ^ 32'd1;
        if (inject_field >= 0 && order == inject_order) begin
            case (inject_field)
                0:  r.insn = p.insn ^ inject_xor[31:0];
                1:  r.trap = p.trap ^ inject_xor[0];
                2:  r.rd_addr = p.rd_addr ^ inject_xor[4:0];
                3:  r.rd_wdata = p.rd_wdata ^ inject_xor[31:0];
                4:  r.pc_rdata = p.pc_rdata ^ inject_xor[31:0];
                5:  r.pc_wdata = p.pc_wdata ^ inject_xor[31:0];
                6:  r.mem_addr = p.mem_addr ^ inject_xor[31:0];
                7:  r.mem_rmask = p.mem_rmask ^ inject_xor[3:0];
                8:  r.mem_wmask = p.mem_wmask ^ inject_xor[3:0];
                9:  r.mem_rdata = p.mem_rdata ^ inject_xor[31:0];
                10: r.mem_wdata = p.mem_wdata ^ inject_xor[31:0];
                11: r.rs1_rdata = p.rs1_rdata ^ inject_xor[31:0];
                12: r.rs2_rdata = p.rs2_rdata ^ inject_xor[31:0];
                default: begin
                    for (int i = 0; i < NUM_CSRS; i++) begin
                        for (int j = 0; j < 4; j++) begin
                            if (inject_field == 16 + 4 * i + j) r.csr[i][j] = p.csr[i][j] ^ inject_xor;
                        end
                    end
                end
            endcase
        end
        return r;
    endfunction

    always_comb begin
        pair = (NRET > 1) && !buf_valid_q && next_valid && next_group && (cur_op != OP_STORE);
        emit = (state_q == S_COMPLETE) && !pair;
        out_valid_d = '0;
        for (int c = 0; c < NRET; c++) out_d[c] = '0;
        order_d    = order_q;
        gap_done_d = gap_done_q;
        if (emit) begin
            if (NRET > 1 && buf_valid_q) begin
                out_valid_d[0]      = 1'b1;
                out_d[0]            = with_faults(slot0_q, order_q, fault_sel);
                out_valid_d[NRET-1] = 1'b1;
                out_d[NRET-1]       = with_faults(cur_pkt, order_q + 64'd1, fault_sel);
                order_d             = order_q + 64'd2;
            end else if (NRET > 1 && fault_sel == FAULT_CHANNEL_GAP && !gap_done_q && order_q >= 64'd4) begin
                out_valid_d[NRET-1] = 1'b1;
                out_d[NRET-1]       = with_faults(cur_pkt, order_q, fault_sel);
                order_d             = order_q + 64'd1;
                gap_done_d          = 1'b1;
            end else begin
                out_valid_d[0] = 1'b1;
                out_d[0]       = with_faults(cur_pkt, order_q, fault_sel);
                order_d        = order_q + 64'd1;
            end
        end
    end

    // ------------------------------------------------------------ sequencer

    always_ff @(posedge clk) begin
        if (rst) begin
            state_q      <= S_FETCH_REQ;
            idx_q        <= '0;
            insn_q       <= '0;
            load_rdata_q <= '0;
            order_q      <= '0;
            buf_valid_q  <= 1'b0;
            slot0_q      <= '0;
            gap_done_q   <= 1'b0;
            out_valid_q  <= '0;
            for (int c = 0; c < NRET; c++) out_q[c] <= '0;
        end else begin
            out_valid_q <= out_valid_d;
            for (int c = 0; c < NRET; c++) out_q[c] <= out_d[c];
            order_q    <= order_d;
            gap_done_q <= gap_done_d;

            case (state_q)
                S_FETCH_REQ: begin
                    if (!cur_valid) state_q <= S_DONE;
                    else if (i_imem_req_ready) state_q <= S_FETCH_WAIT;
                end
                S_FETCH_WAIT: begin
                    if (i_imem_rsp_valid) begin
                        insn_q <= fetched_word;
                        if (cur_op == OP_LOAD) state_q <= S_LOAD_REQ;
                        else if (cur_op == OP_STORE && late_store) state_q <= S_STORE_REQ;
                        else state_q <= S_COMPLETE;
                    end
                end
                S_LOAD_REQ: begin
                    if (i_dmem_req_ready) state_q <= S_LOAD_WAIT;
                end
                S_LOAD_WAIT: begin
                    if (i_dmem_rsp_valid) begin
                        load_rdata_q <= (i_dmem_rsp_rdata >> (8 * cur_mem_addr[1:0])) & byte_bits(cur_mask);
                        state_q      <= S_COMPLETE;
                    end
                end
                S_COMPLETE: begin
                    if (pair) begin
                        slot0_q     <= cur_pkt;
                        buf_valid_q <= 1'b1;
                        idx_q       <= idx_q + 32'd1;
                        state_q     <= S_FETCH_REQ;
                    end else begin
                        buf_valid_q <= 1'b0;
                        if (cur_op == OP_STORE && !late_store) begin
                            state_q <= S_STORE_REQ;
                        end else begin
                            idx_q   <= idx_q + 32'd1;
                            state_q <= S_FETCH_REQ;
                        end
                    end
                end
                S_STORE_REQ: begin
                    if (i_dmem_req_ready) state_q <= S_STORE_WAIT;
                end
                S_STORE_WAIT: begin
                    if (i_dmem_rsp_valid) begin
                        if (!late_store) begin
                            idx_q   <= idx_q + 32'd1;
                            state_q <= S_FETCH_REQ;
                        end else if (fault_sel == FAULT_LOSE_EXIT && !next_valid) begin
                            state_q <= S_DONE;
                        end else begin
                            state_q <= S_COMPLETE;
                        end
                    end
                end
                default: state_q <= S_DONE;
            endcase
        end
    end

    // ------------------------------------------------------------- RVFI

    for (genvar c = 0; c < NRET; c++) begin : g_rvfi
        assign o_rvfi_valid[c]              = out_valid_q[c];
        assign o_rvfi_order[64*c+:64]       = out_q[c].order;
        assign o_rvfi_insn[32*c+:32]        = out_q[c].insn;
        assign o_rvfi_trap[c]               = out_q[c].trap;
        assign o_rvfi_halt[c]               = 1'b0;
        assign o_rvfi_intr[c]               = 1'b0;
        assign o_rvfi_mode[2*c+:2]          = 2'd3;
        assign o_rvfi_ixl[2*c+:2]           = 2'd1;
        assign o_rvfi_rs1_addr[5*c+:5]      = out_q[c].rs1_addr;
        assign o_rvfi_rs2_addr[5*c+:5]      = out_q[c].rs2_addr;
        assign o_rvfi_rs1_rdata[32*c+:32]   = out_q[c].rs1_rdata;
        assign o_rvfi_rs2_rdata[32*c+:32]   = out_q[c].rs2_rdata;
        assign o_rvfi_rd_addr[5*c+:5]       = out_q[c].rd_addr;
        assign o_rvfi_rd_wdata[32*c+:32]    = out_q[c].rd_wdata;
        assign o_rvfi_pc_rdata[32*c+:32]    = out_q[c].pc_rdata;
        assign o_rvfi_pc_wdata[32*c+:32]    = out_q[c].pc_wdata;
        assign o_rvfi_mem_addr[32*c+:32]    = out_q[c].mem_addr;
        assign o_rvfi_mem_rmask[4*c+:4]     = out_q[c].mem_rmask;
        assign o_rvfi_mem_wmask[4*c+:4]     = out_q[c].mem_wmask;
        assign o_rvfi_mem_rdata[32*c+:32]   = out_q[c].mem_rdata;
        assign o_rvfi_mem_wdata[32*c+:32]   = out_q[c].mem_wdata;

        assign o_rvfi_csr_mstatus_rmask[32*c+:32]  = out_q[c].csr[0][0][31:0];
        assign o_rvfi_csr_mstatus_wmask[32*c+:32]  = out_q[c].csr[0][1][31:0];
        assign o_rvfi_csr_mstatus_rdata[32*c+:32]  = out_q[c].csr[0][2][31:0];
        assign o_rvfi_csr_mstatus_wdata[32*c+:32]  = out_q[c].csr[0][3][31:0];
        assign o_rvfi_csr_misa_rmask[32*c+:32]     = out_q[c].csr[1][0][31:0];
        assign o_rvfi_csr_misa_wmask[32*c+:32]     = out_q[c].csr[1][1][31:0];
        assign o_rvfi_csr_misa_rdata[32*c+:32]     = out_q[c].csr[1][2][31:0];
        assign o_rvfi_csr_misa_wdata[32*c+:32]     = out_q[c].csr[1][3][31:0];
        assign o_rvfi_csr_mie_rmask[32*c+:32]      = out_q[c].csr[2][0][31:0];
        assign o_rvfi_csr_mie_wmask[32*c+:32]      = out_q[c].csr[2][1][31:0];
        assign o_rvfi_csr_mie_rdata[32*c+:32]      = out_q[c].csr[2][2][31:0];
        assign o_rvfi_csr_mie_wdata[32*c+:32]      = out_q[c].csr[2][3][31:0];
        assign o_rvfi_csr_mtvec_rmask[32*c+:32]    = out_q[c].csr[3][0][31:0];
        assign o_rvfi_csr_mtvec_wmask[32*c+:32]    = out_q[c].csr[3][1][31:0];
        assign o_rvfi_csr_mtvec_rdata[32*c+:32]    = out_q[c].csr[3][2][31:0];
        assign o_rvfi_csr_mtvec_wdata[32*c+:32]    = out_q[c].csr[3][3][31:0];
        assign o_rvfi_csr_mscratch_rmask[32*c+:32] = out_q[c].csr[4][0][31:0];
        assign o_rvfi_csr_mscratch_wmask[32*c+:32] = out_q[c].csr[4][1][31:0];
        assign o_rvfi_csr_mscratch_rdata[32*c+:32] = out_q[c].csr[4][2][31:0];
        assign o_rvfi_csr_mscratch_wdata[32*c+:32] = out_q[c].csr[4][3][31:0];
        assign o_rvfi_csr_mepc_rmask[32*c+:32]     = out_q[c].csr[5][0][31:0];
        assign o_rvfi_csr_mepc_wmask[32*c+:32]     = out_q[c].csr[5][1][31:0];
        assign o_rvfi_csr_mepc_rdata[32*c+:32]     = out_q[c].csr[5][2][31:0];
        assign o_rvfi_csr_mepc_wdata[32*c+:32]     = out_q[c].csr[5][3][31:0];
        assign o_rvfi_csr_mcause_rmask[32*c+:32]   = out_q[c].csr[6][0][31:0];
        assign o_rvfi_csr_mcause_wmask[32*c+:32]   = out_q[c].csr[6][1][31:0];
        assign o_rvfi_csr_mcause_rdata[32*c+:32]   = out_q[c].csr[6][2][31:0];
        assign o_rvfi_csr_mcause_wdata[32*c+:32]   = out_q[c].csr[6][3][31:0];
        assign o_rvfi_csr_mtval_rmask[32*c+:32]    = out_q[c].csr[7][0][31:0];
        assign o_rvfi_csr_mtval_wmask[32*c+:32]    = out_q[c].csr[7][1][31:0];
        assign o_rvfi_csr_mtval_rdata[32*c+:32]    = out_q[c].csr[7][2][31:0];
        assign o_rvfi_csr_mtval_wdata[32*c+:32]    = out_q[c].csr[7][3][31:0];
        assign o_rvfi_csr_mip_rmask[32*c+:32]      = out_q[c].csr[8][0][31:0];
        assign o_rvfi_csr_mip_wmask[32*c+:32]      = out_q[c].csr[8][1][31:0];
        assign o_rvfi_csr_mip_rdata[32*c+:32]      = out_q[c].csr[8][2][31:0];
        assign o_rvfi_csr_mip_wdata[32*c+:32]      = out_q[c].csr[8][3][31:0];
        assign o_rvfi_csr_mcycle_rmask[64*c+:64]   = out_q[c].csr[9][0];
        assign o_rvfi_csr_mcycle_wmask[64*c+:64]   = out_q[c].csr[9][1];
        assign o_rvfi_csr_mcycle_rdata[64*c+:64]   = out_q[c].csr[9][2];
        assign o_rvfi_csr_mcycle_wdata[64*c+:64]   = out_q[c].csr[9][3];
        assign o_rvfi_csr_minstret_rmask[64*c+:64] = out_q[c].csr[10][0];
        assign o_rvfi_csr_minstret_wmask[64*c+:64] = out_q[c].csr[10][1];
        assign o_rvfi_csr_minstret_rdata[64*c+:64] = out_q[c].csr[10][2];
        assign o_rvfi_csr_minstret_wdata[64*c+:64] = out_q[c].csr[10][3];

        // The 32-bit CSRs leave the high half of their record fields unused.
        /* verilator lint_off UNUSEDSIGNAL */
        logic [8:0][3:0][31:0] csr_hi_unused;
        /* verilator lint_on UNUSEDSIGNAL */
        for (genvar i = 0; i < 9; i++) begin : g_csr_hi
            for (genvar j = 0; j < 4; j++) begin : g_part
                assign csr_hi_unused[i][j] = out_q[c].csr[i][j][63:32];
            end
        end
    end

    // Inputs and bits the stub does not use: bus errors never occur (the
    // harness stops instead, spec section 2), interrupts are tied off until
    // M4, the record flag bits above bit 20 other than bit 31 are reserved, and
    // the group flag (bit 19) is read from the next record only. The 32-bit
    // CSRs use the low half of their 64-bit record fields.
    /* verilator lint_off UNUSEDSIGNAL */
    logic unused_ok;
    assign unused_ok = &{1'b0, i_imem_rsp_err, i_dmem_rsp_err, i_irq_m_soft, i_irq_m_timer, i_irq_m_ext,
                         i_irq_s_ext, cur_flags[30:19], next_flags[30:20], next_flags[18:0]};
    /* verilator lint_on UNUSEDSIGNAL */

endmodule

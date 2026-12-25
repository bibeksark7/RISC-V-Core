// Functional coverage inside the in-order core (verification plan section 4: hazards,
// traps in the pipeline, memory ports and counter carries), bound to inorder_core.
//
// An event counts once, in the cycle in which the instruction leaves its stage, except
// where a bin counts cycles (in_flight). The memory ports are tracked with counters of
// its own, not with those of the core.
module inorder_cov
    import core_pkg::*;
(
    input logic         clk,
    input logic         rst,

    input logic         id_valid,
    input logic         id_go,
    input logic [4:0]   id_rs1,
    input logic [4:0]   id_rs2,

    input logic         ex_valid,
    input logic         ex_go,
    input instr_class_e ex_cls,
    input logic         ex_div,        // with CLASS_MULDIV: divide or remainder
    input logic [4:0]   ex_rs1,
    input logic [4:0]   ex_rs2,
    input logic [4:0]   ex_rd,
    input logic         ex_exc_before, // the exception of an instruction in EX was found before
    input logic         ex_exc,        // it leaves EX with an exception
    input logic         md_start,      // the multiply/divide unit takes its operands
    input logic         md_running,    // the multiply/divide unit works on it

    input logic         mem_valid,
    input logic         mem_exc,
    input logic [3:0]   mem_cause,
    input logic         mem_trap,      // the trap is taken
    input logic [4:0]   mem_rd,

    input logic         wb_valid,
    input logic         wb_go,
    input logic         wb_load,
    input logic         wb_store,
    input logic [4:0]   wb_rd,

    input logic         redirect,
    input logic         imem_req_valid,
    input logic         imem_req_ready,
    input logic         imem_rsp_valid,
    input logic         dmem_req_valid,
    input logic         dmem_req_ready,
    input logic         dmem_rsp_valid,

    input logic [63:0]  mcycle,
    input logic [63:0]  minstret
);

    typedef enum logic [2:0] {FROM_REGFILE, FROM_MEM, FROM_MEM_NOT_WB, FROM_WB_RESULT, FROM_WB_LOAD} source_e;
    typedef enum logic [2:0] {WB_EMPTY, WB_LOAD, WB_STORE, WB_OTHER} wb_e;
    typedef enum logic [2:0] {DEP_NONE, DEP_RS1, DEP_RS2, DEP_BOTH} dep_e;

    // ---------------------------------------------------------- covergroups

    // A coverpoint named x_* is only an axis of a cross and has no goal of its own.

    // Where the operands come from when an instruction leaves EX or, for a multiply or
    // divide, when the unit takes them. mem_not_wb: MEM and WB both hold a value for the
    // register, and the newer one in MEM is taken.
    covergroup cg_forward with function sample (instr_class_e user, source_e from1, source_e from2);
        x_user1: coverpoint user {
            option.weight = 0;
            bins alu = {CLASS_ALU}; bins muldiv = {CLASS_MULDIV}; bins branch = {CLASS_BRANCH};
            bins jalr = {CLASS_JALR}; bins load = {CLASS_LOAD}; bins store = {CLASS_STORE};
            bins csr = {CLASS_CSR};
        }
        x_user2: coverpoint user {
            option.weight = 0;
            bins alu = {CLASS_ALU}; bins muldiv = {CLASS_MULDIV}; bins branch = {CLASS_BRANCH};
            bins store = {CLASS_STORE};
        }
        x_source1: coverpoint from1 {
            option.weight = 0;
            bins mem = {FROM_MEM}; bins mem_not_wb = {FROM_MEM_NOT_WB};
            bins wb_result = {FROM_WB_RESULT}; bins wb_load = {FROM_WB_LOAD};
        }
        x_source2: coverpoint from2 {
            option.weight = 0;
            bins mem = {FROM_MEM}; bins mem_not_wb = {FROM_MEM_NOT_WB};
            bins wb_result = {FROM_WB_RESULT}; bins wb_load = {FROM_WB_LOAD};
        }
        rs1: cross x_source1, x_user1;
        rs2: cross x_source2, x_user2;
    endgroup

    // The operand's producer leaves WB while the instruction still waits in EX.
    covergroup cg_kept with function sample (logic rs1, logic rs2);
        operand1: coverpoint rs1 { bins kept = {1}; }
        operand2: coverpoint rs2 { bins kept = {1}; }
    endgroup

    // An instruction in ID waited for the load, multiply or divide that leaves EX.
    covergroup cg_wait with function sample (dep_e load, dep_e mul, dep_e div);
        load_use: coverpoint load { bins rs1 = {DEP_RS1}; bins rs2 = {DEP_RS2}; bins both = {DEP_BOTH}; }
        mul_busy: coverpoint mul { bins rs1 = {DEP_RS1}; bins rs2 = {DEP_RS2}; bins both = {DEP_BOTH}; }
        div_busy: coverpoint div { bins rs1 = {DEP_RS1}; bins rs2 = {DEP_RS2}; bins both = {DEP_BOTH}; }
    endgroup

    // Sampled when a trap is taken. older_*: older instructions that were in the later
    // stages when the trapping instruction left ID or EX, for exceptions found there.
    covergroup cg_trap_stage with function sample (
        logic [3:0] cause_value, wb_e wb_holds, logic in_id, logic [2:0] at_id, logic in_ex, logic [1:0] at_ex,
        logic waited_load, logic waited_store, logic ex_full, instr_class_e ex_holds, logic ex_running);
        x_cause: coverpoint cause_value {
            option.weight = 0;
            bins insn_misaligned = {0}; bins insn_fault = {1}; bins illegal_insn = {2};
            bins breakpoint = {3}; bins load_misaligned = {4}; bins load_fault = {5};
            bins store_misaligned = {6}; bins store_fault = {7}; bins ecall_m = {11};
        }
        x_wb: coverpoint wb_holds {
            option.weight = 0;
            bins empty = {WB_EMPTY}; bins load = {WB_LOAD}; bins store = {WB_STORE}; bins other = {WB_OTHER};
        }
        in_wb: cross x_cause, x_wb;
        older_in_ex_at_id: coverpoint at_id[2] iff (in_id) { bins yes = {1}; }
        older_in_mem_at_id: coverpoint at_id[1] iff (in_id) { bins yes = {1}; }
        older_in_wb_at_id: coverpoint at_id[0] iff (in_id) { bins yes = {1}; }
        older_in_mem_at_ex: coverpoint at_ex[1] iff (in_ex) { bins yes = {1}; }
        older_in_wb_at_ex: coverpoint at_ex[0] iff (in_ex) { bins yes = {1}; }
        // The trap waits in MEM for the data port to answer an older instruction.
        waits_for_load: coverpoint waited_load { bins yes = {1}; }
        waits_for_store: coverpoint waited_store { bins yes = {1}; }
        // The younger instruction in EX, which must have no effect.
        drops: coverpoint ex_holds iff (ex_full) {
            bins alu = {CLASS_ALU}; bins branch = {CLASS_BRANCH}; bins jal = {CLASS_JAL};
            bins jalr = {CLASS_JALR}; bins load = {CLASS_LOAD}; bins store = {CLASS_STORE};
            bins muldiv = {CLASS_MULDIV}; bins csr = {CLASS_CSR}; bins trap = {CLASS_ILLEGAL};
        }
        drops_running_muldiv: coverpoint ex_running iff (ex_full) { bins yes = {1}; }
    endgroup

    // Requests by the number already in flight; cycles by the number in flight.
    covergroup cg_port with function sample (
        logic i_valid, logic i_ready, logic [1:0] i_count, logic d_valid, logic d_ready, logic [1:0] d_count);
        imem_accepted: coverpoint i_count iff (i_valid && i_ready) { bins with_0 = {0}; bins with_1 = {1}; }
        imem_stalled: coverpoint i_count iff (i_valid && !i_ready) { bins with_0 = {0}; bins with_1 = {1}; }
        imem_in_flight: coverpoint i_count { bins none = {0}; bins one = {1}; bins two = {2}; }
        dmem_accepted: coverpoint d_count iff (d_valid && d_ready) { bins with_0 = {0}; bins with_1 = {1}; }
        dmem_stalled: coverpoint d_count iff (d_valid && !d_ready) { bins with_0 = {0}; bins with_1 = {1}; }
        dmem_in_flight: coverpoint d_count { bins none = {0}; bins one = {1}; bins two = {2}; }
    endgroup

    // outstanding: fetch requests in flight after the cycle of a redirect.
    // late_fetch: a response to one of them, by how many there were.
    // late_load: a data response that belongs to no instruction in WB, that is, to a load
    // that was dropped after its request.
    covergroup cg_discard with function sample (
        logic redirected, logic [1:0] count, logic waits, logic i_late, logic [1:0] i_count,
        logic d_late, logic [1:0] d_count);
        outstanding: coverpoint count iff (redirected) { bins none = {0}; bins one = {1}; bins two = {2}; }
        redirect_while_request_waits: coverpoint waits iff (redirected) { bins yes = {1}; }
        late_fetch: coverpoint i_count iff (i_late) { bins one = {1}; bins two = {2}; }
        late_load: coverpoint d_count iff (d_late) { bins one = {1}; bins two = {2}; }
    endgroup

    covergroup cg_carry with function sample (logic cycle, logic instret);
        mcycle: coverpoint cycle { bins carry = {1}; }
        minstret: coverpoint instret { bins carry = {1}; }
    endgroup

    cg_forward    u_forward    = new;
    cg_kept       u_kept       = new;
    cg_wait       u_wait       = new;
    cg_trap_stage u_trap_stage = new;
    cg_port       u_port       = new;
    cg_discard    u_discard    = new;
    cg_carry      u_carry      = new;

    // ------------------------------------------------------------- hazards

    function automatic source_e source(logic [4:0] reg_number);
        logic in_mem = mem_valid && mem_rd == reg_number;
        logic in_wb = wb_valid && wb_rd == reg_number;
        if (reg_number == '0) return FROM_REGFILE;
        if (in_mem) return in_wb ? FROM_MEM_NOT_WB : FROM_MEM;
        if (in_wb) return wb_load ? FROM_WB_LOAD : FROM_WB_RESULT;
        return FROM_REGFILE;
    endfunction

    // How the instruction in ID depends on the one in EX.
    dep_e dep;
    logic waited_for_md_q;

    always_comb begin
        dep = DEP_NONE;
        if (id_valid && ex_valid && ex_rd != '0) begin
            unique case ({ex_rd == id_rs2, ex_rd == id_rs1})
                2'b01:   dep = DEP_RS1;
                2'b10:   dep = DEP_RS2;
                2'b11:   dep = DEP_BOTH;
                default: dep = DEP_NONE;
            endcase
        end
    end

    always_ff @(posedge clk) begin
        if (rst || ex_go || redirect) waited_for_md_q <= 1'b0;
        else if (md_running && dep != DEP_NONE) waited_for_md_q <= 1'b1;
    end

    always_ff @(posedge clk) begin
        if (!rst && (ex_cls == CLASS_MULDIV ? md_start : ex_go)) begin
            u_forward.sample(ex_cls, source(ex_rs1), source(ex_rs2));
        end
        if (!rst && ex_go) begin
            u_wait.sample(ex_cls == CLASS_LOAD && !id_go ? dep : DEP_NONE,
                ex_cls == CLASS_MULDIV && !ex_div && waited_for_md_q ? dep : DEP_NONE,
                ex_cls == CLASS_MULDIV && ex_div && waited_for_md_q ? dep : DEP_NONE);
        end
        if (!rst && ex_valid && !ex_go && wb_go) begin
            u_kept.sample(source(ex_rs1) inside {FROM_WB_RESULT, FROM_WB_LOAD},
                source(ex_rs2) inside {FROM_WB_RESULT, FROM_WB_LOAD});
        end
    end

    // --------------------------------------------------------------- traps

    logic [2:0] ex_at_id_q, mem_at_id_q;  // EX, MEM, WB were full
    logic [1:0] mem_at_ex_q;              // MEM, WB were full
    logic       mem_in_id_q, mem_in_ex_q, waited_load_q, waited_store_q;
    wb_e        wb_holds;

    always_comb begin
        wb_holds = WB_OTHER;
        if (!wb_valid) wb_holds = WB_EMPTY;
        else if (wb_load) wb_holds = WB_LOAD;
        else if (wb_store) wb_holds = WB_STORE;
    end

    always_ff @(posedge clk) begin
        if (id_go) ex_at_id_q <= {ex_valid, mem_valid, wb_valid};
        if (ex_go) begin
            mem_at_id_q    <= ex_at_id_q;
            mem_at_ex_q    <= {mem_valid, wb_valid};
            mem_in_id_q    <= ex_exc_before;
            mem_in_ex_q    <= ex_exc && !ex_exc_before;
            waited_load_q  <= 1'b0;
            waited_store_q <= 1'b0;
        end else if (mem_valid && mem_exc && wb_valid && !wb_go) begin
            waited_load_q  <= wb_load;
            waited_store_q <= wb_store;
        end
        if (!rst && mem_trap) begin
            u_trap_stage.sample(mem_cause, wb_holds, mem_in_id_q, mem_at_id_q, mem_in_ex_q, mem_at_ex_q,
                waited_load_q, waited_store_q, ex_valid, ex_cls, md_running);
        end
    end

    // -------------------------------------------------------- memory ports

    logic [1:0] fetches_q, fetches_d, accesses_q, accesses_d;  // in flight
    logic [1:0] late_q;           // of the fetches, those from before a redirect
    logic [1:0] at_redirect_q;    // fetches in flight at that redirect
    logic       waiting_is_late_q;  // the waiting request is from before a redirect

    assign fetches_d  = fetches_q + 2'(imem_req_valid && imem_req_ready) - 2'(imem_rsp_valid);
    assign accesses_d = accesses_q + 2'(dmem_req_valid && dmem_req_ready) - 2'(dmem_rsp_valid);

    always_ff @(posedge clk) begin
        if (rst) begin
            fetches_q         <= '0;
            accesses_q        <= '0;
            late_q            <= '0;
            at_redirect_q     <= '0;
            waiting_is_late_q <= 1'b0;
        end else begin
            fetches_q  <= fetches_d;
            accesses_q <= accesses_d;
            if (redirect) begin
                late_q            <= fetches_d;
                at_redirect_q     <= fetches_d;
                waiting_is_late_q <= imem_req_valid && !imem_req_ready;
            end else begin
                late_q <= late_q - 2'(imem_rsp_valid && late_q != '0) +
                    2'(waiting_is_late_q && imem_req_ready);
                if (imem_req_ready) waiting_is_late_q <= 1'b0;
            end
            u_port.sample(imem_req_valid, imem_req_ready, fetches_q, dmem_req_valid, dmem_req_ready, accesses_q);
            u_discard.sample(redirect, fetches_d, imem_req_valid && !imem_req_ready,
                imem_rsp_valid && late_q != '0, at_redirect_q,
                dmem_rsp_valid && !(wb_valid && (wb_load || wb_store)), accesses_q);
        end
    end

    // ------------------------------------------------------------ counters

    logic [63:0] mcycle_q, minstret_q;

    function automatic logic carried(logic [63:0] before_, logic [63:0] now);
        return before_[31:0] == '1 && now == before_ + 64'd1;
    endfunction

    always_ff @(posedge clk) begin
        mcycle_q   <= mcycle;
        minstret_q <= minstret;
        if (!rst && (carried(mcycle_q, mcycle) || carried(minstret_q, minstret))) begin
            u_carry.sample(carried(mcycle_q, mcycle), carried(minstret_q, minstret));
        end
    end

endmodule

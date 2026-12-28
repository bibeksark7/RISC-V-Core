// Finds the events that the waveform is meant to show, and reports each one to the
// simulation program (main.cpp), which knows the time. Bound to the in-order core.
//
//   forwarding   an instruction leaves EX with rs1 from MEM, while WB and the register
//                file each hold another, older value of the same register. This shows
//                that the newest value wins. The value in the register file must not be
//                0, so that it is a real result and not the state after reset.
//   load-use     an instruction waits in ID because the load in EX writes its rs1.
module wave_events (
    input logic        clk,
    input logic        rst,
    input logic        forward,       // the event as described above
    input logic        load_use,
    input logic [4:0]  ex_rs1,
    input logic [31:0] id_pc,
    input logic [31:0] ex_pc,
    input logic [31:0] mem_pc,
    input logic [31:0] mem_value,
    input logic [31:0] wb_value,
    input logic [31:0] read_value,    // what the register file gave in ID
    input logic [4:0]  load_rd
);

    import "DPI-C" function void wave_forward(
        input int unsigned register_number,
        input int unsigned consumer_pc,
        input int unsigned producer_pc,
        input int unsigned mem_value,
        input int unsigned wb_value,
        input int unsigned read_value
    );
    import "DPI-C" function void wave_load_use(
        input int unsigned register_number,
        input int unsigned consumer_pc,
        input int unsigned load_pc
    );

    always_ff @(posedge clk) begin
        if (!rst && forward)
            wave_forward({27'b0, ex_rs1}, ex_pc, mem_pc, mem_value, wb_value, read_value);
        if (!rst && load_use) wave_load_use({27'b0, load_rd}, id_pc, ex_pc);
    end

endmodule

bind inorder_core wave_events u_wave_events (
    .clk       (clk),
    .rst       (rst),
    .forward   (ex_go && ex_q.dec.rs1 != '0 &&
                mem_valid_q && mem_q.rd == ex_q.dec.rs1 && mem_has_value &&
                wb_valid_q && wb_q.rd == ex_q.dec.rs1 && wb_has_value &&
                mem_q.result != wb_value && mem_q.result != ex_q.rs1_data &&
                wb_value != ex_q.rs1_data && ex_q.rs1_data != '0),
    .load_use  (id_load_use && ex_q.dec.rd == id_dec.rs1),
    .ex_rs1    (ex_q.dec.rs1),
    .id_pc     (id_pc),
    .ex_pc     (ex_q.pc),
    .mem_pc    (mem_q.pc),
    .mem_value (mem_q.result),
    .wb_value  (wb_value),
    .read_value(ex_q.rs1_data),
    .load_rd   (ex_q.dec.rd)
);

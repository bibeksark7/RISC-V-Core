// Binds the data port and pipeline assertions to the in-order core.
bind inorder_core dmem_sva #(.MAX_OUTSTANDING(DMEM_MAX_OUTSTANDING)) u_dmem_sva (.*);
bind inorder_core inorder_sva u_inorder_sva (
    .clk             (clk),
    .rst             (rst),
    .i_dmem_rsp_valid(i_dmem_rsp_valid),
    .data_accept     (o_dmem_req_valid && i_dmem_req_ready),
    .wb_access       (wb_valid_q && (wb_q.load || wb_q.store)),
    .fence_i         (mem_go && mem_q.cls == core_pkg::CLASS_FENCE_I),
    .issue           (id_go),
    .stalls          (events[3:0]),
    .ex_redirect     (ex_redirect),
    .mem_redirect    (mem_redirect)
);

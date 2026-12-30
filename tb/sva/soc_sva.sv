// Assertions on the system on chip (verification plan SOC-2, spec sections 2.1 and 2.2). The address
// decoder looks at two bits only, because the core's region table has rejected every address outside the
// two regions. This checks that it has.
module soc_sva #(
    parameter int RAM_BYTES = 131072
) (
    input logic        clk,
    input logic        rst,
    input logic        imem_req_valid,
    input logic [31:0] imem_req_addr,
    input logic        dmem_req_valid,
    input logic [31:0] dmem_req_addr,
    input logic        ram_rsp_valid,
    input logic        uart_rsp_valid,
    input logic        output_rsp_valid
);

    function automatic logic in_ram(input logic [31:0] addr);
        return addr >= 32'h8000_0000 && addr - 32'h8000_0000 < 32'(RAM_BYTES);
    endfunction

    a_fetch_from_ram :
    assert property (@(posedge clk) disable iff (rst) imem_req_valid |-> in_ram(imem_req_addr))
    else $error("SOC-2: a fetch request outside the RAM");

    a_data_in_a_region :
    assert property (@(posedge clk) disable iff (rst) dmem_req_valid |-> in_ram(dmem_req_addr) ||
        (dmem_req_addr >= 32'h1000_0000 && dmem_req_addr < 32'h1000_2000))
    else $error("SOC-2: a data request outside both regions");

    a_one_response :
    assert property (@(posedge clk) disable iff (rst)
        $onehot0({ram_rsp_valid, uart_rsp_valid, output_rsp_valid}))
    else $error("SOC-2: two units answer in the same cycle");

endmodule

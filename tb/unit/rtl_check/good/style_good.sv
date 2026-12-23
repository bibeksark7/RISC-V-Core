// A module that passes every RTL check. It uses the constructs the RTL relies
// on: a package import in the header, struct ports, a packed-array parameter,
// an automatic function, a named generate block and an instance.
module style_good
    import style_pkg::*;
#(
    parameter int                 REGIONS = 2,
    parameter logic [REGIONS-1:0][31:0] BASE = {32'd9, 32'd5}
) (
    input  logic               clk,
    input  logic               rst,
    input  item_t              i_item,
    output item_t              o_item,
    output logic [REGIONS-1:0] o_hit
);

    function automatic logic [3:0] increment(input logic [3:0] a);
        return a + 4'd1;
    endfunction

    item_t item_d;

    always_comb begin
        item_d = i_item;
        unique case (i_item.kind)
            KIND_A:  item_d.value = increment(i_item.value);
            KIND_B:  item_d.kind = KIND_C;
            default: item_d = '0;
        endcase
    end

    always_ff @(posedge clk) begin
        if (rst) o_item <= '0;
        else o_item <= item_d;
    end

    for (genvar r = 0; r < REGIONS; r++) begin : g_region
        style_compare #(
            .BASE(BASE[r])
        ) u_compare (
            .i_value(i_item.value),
            .o_hit  (o_hit[r])
        );
    end

endmodule

// Two functions that give the same result: the items of one case return it, as in
// rtl/common/decoder.sv, the items of the other assign it. test_verilator_return.py runs them and
// looks at Verilator's line coverage of the items.
module return_case;

    function automatic logic [7:0] by_return(input logic [1:0] op, input logic odd);
        unique case (op)
            2'b00:   return odd ? 8'd11 : 8'd10;
            2'b01:   return 8'd20;
            2'b10:   return 8'd30;
            default: return 8'd40;
        endcase
    endfunction

    function automatic logic [7:0] by_assignment(input logic [1:0] op, input logic odd);
        unique case (op)
            2'b00:   by_assignment = odd ? 8'd11 : 8'd10;
            2'b01:   by_assignment = 8'd20;
            2'b10:   by_assignment = 8'd30;
            default: by_assignment = 8'd40;
        endcase
    endfunction

    int calls;

    initial begin
        // Not a constant, so that nothing is computed when the model is built.
        if (!$value$plusargs("calls=%d", calls)) $fatal(1, "no +calls");
        for (int i = 0; i < calls; i++) begin
            $display("%b %0d %0d", i[1:0], by_return(i[1:0], i[2]), by_assignment(i[1:0], i[2]));
        end
        $finish;
    end

endmodule

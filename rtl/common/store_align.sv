// Places store data on the byte lanes of the data port (spec section 3.2).
// Combinational.
//
//   i_offset   bits 1:0 of the address, aligned to the size
//   i_size     0 byte, 1 half, 2 word
//   i_data     value to store, in the low bits
//   o_wdata    data on its byte lanes; the lanes that are not enabled hold copies of it
//   o_wstrb    byte enables
module store_align (
    input  logic [1:0]  i_offset,
    input  logic [1:0]  i_size,
    input  logic [31:0] i_data,
    output logic [31:0] o_wdata,
    output logic [3:0]  o_wstrb
);

    // Repeating the data on every lane it can go to needs no shifter.
    always_comb begin
        unique case (i_size)
            2'd0: begin
                o_wdata = {4{i_data[7:0]}};
                o_wstrb = 4'b0001 << i_offset;
            end
            2'd1: begin
                o_wdata = {2{i_data[15:0]}};
                o_wstrb = 4'b0011 << i_offset;
            end
            default: begin
                o_wdata = i_data;
                o_wstrb = 4'b1111;
            end
        endcase
    end

endmodule

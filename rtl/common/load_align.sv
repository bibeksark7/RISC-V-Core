// Takes a load's value out of the aligned word that the data port returns
// (spec section 3.2). Combinational.
//
//   i_offset     bits 1:0 of the address, aligned to the size
//   i_size       0 byte, 1 half, 2 word
//   i_unsigned   zero-extend a byte or half instead of extending its sign
//   i_rdata      the aligned word
//   o_data       register value
module load_align (
    input  logic [1:0]  i_offset,
    input  logic [1:0]  i_size,
    input  logic        i_unsigned,
    input  logic [31:0] i_rdata,
    output logic [31:0] o_data
);

    logic [7:0]  data_byte;
    logic [15:0] data_half;

    always_comb begin
        unique case (i_offset)
            2'd0:    data_byte = i_rdata[7:0];
            2'd1:    data_byte = i_rdata[15:8];
            2'd2:    data_byte = i_rdata[23:16];
            default: data_byte = i_rdata[31:24];
        endcase
        data_half = i_offset[1] ? i_rdata[31:16] : i_rdata[15:0];

        unique case (i_size)
            2'd0:    o_data = {{24{data_byte[7] && !i_unsigned}}, data_byte};
            2'd1:    o_data = {{16{data_half[15] && !i_unsigned}}, data_half};
            default: o_data = i_rdata;
        endcase
    end

endmodule

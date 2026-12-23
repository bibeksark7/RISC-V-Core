// Physical memory attributes of an address (spec section 2). Combinational.
//
//   i_addr   byte address of an access that does not cross a multiple of the
//            fetch block size
//   o_attr   attributes of its region: bit 0 read, bit 1 write, bit 2 execute,
//            bit 3 I/O; all 0 outside every region
//
// Regions must not overlap. Their bases and sizes are multiples of
// ALIGN_BYTES, so the attributes of one byte hold for the whole access. The
// parameter checks fail elaboration otherwise.
module pma_check #(
    parameter int                               PMA_REGIONS = 1,
    parameter logic [PMA_REGIONS-1:0][31:0]     PMA_BASE    = 32'h8000_0000,
    parameter logic [PMA_REGIONS-1:0][31:0]     PMA_SIZE    = 32'h0100_0000,
    parameter logic [PMA_REGIONS-1:0][3:0]      PMA_ATTR    = 4'b0111,
    parameter logic [31:0]                      ALIGN_BYTES = 32'd4
) (
    input  logic [31:0] i_addr,
    output logic [3:0]  o_attr
);

`ifndef ALTERA_RESERVED_QIS  // Quartus has no $error at elaboration; lint checks its builds
    generate
        for (genvar r = 0; r < PMA_REGIONS; r++) begin : g_check
            if ((PMA_BASE[r] | PMA_SIZE[r]) % ALIGN_BYTES != 0) begin : g_align
                $error("pma_check: a region's base or size is not a multiple of ALIGN_BYTES");
            end
            // The last address must not wrap; a region may end at 2^32.
            if (PMA_SIZE[r] == 0 || PMA_BASE[r] + (PMA_SIZE[r] - 32'd1) < PMA_BASE[r]) begin : g_size
                $error("pma_check: a region is empty or extends past the address space");
            end
            for (genvar s = r + 1; s < PMA_REGIONS; s++) begin : g_overlap
                if (PMA_BASE[r] <= PMA_BASE[s] + (PMA_SIZE[s] - 32'd1) &&
                    PMA_BASE[s] <= PMA_BASE[r] + (PMA_SIZE[r] - 32'd1)) begin : g_error
                    $error("pma_check: two regions overlap");
                end
            end
        end
    endgenerate
`endif

    always_comb begin
        o_attr = '0;
        for (int r = 0; r < PMA_REGIONS; r++) begin
            if (i_addr >= PMA_BASE[r] && i_addr - PMA_BASE[r] < PMA_SIZE[r]) o_attr |= PMA_ATTR[r];
        end
    end

endmodule

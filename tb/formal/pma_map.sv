// The memory map of spec section 2 for riscv-formal (RISCV_FORMAL_PMA_MAP): RAM
// is the only region of the core before Milestone 4.
//
//   address, log2len   an access of 2^log2len bytes
//   R, W, X            it may read, write, fetch
//
// Written from the specification, not from the core's parameters or pma_check:
// a core that uses another map fails the checks. The core does not support
// misaligned data accesses at any address (spec section 1), so they are
// neither readable nor writable here, and the checks require a trap.
module formal_pma_map (
    input  wire [31:0] address,
    input  wire [ 1:0] log2len,
    output wire        R,
    output wire        W,
    output wire        X
);

    wire ram = address >= 32'h8000_0000 && address <= 32'h80FF_FFFF;
    wire aligned = (address & ((32'd1 << log2len) - 32'd1)) == 32'd0;

    assign R = ram && aligned;
    assign W = ram && aligned;
    assign X = ram;

endmodule

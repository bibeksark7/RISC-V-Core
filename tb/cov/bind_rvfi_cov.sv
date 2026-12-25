// Binds the coverage of the RVFI port to the simulation top level.
bind tb_top rvfi_cov #(.NRET(NRET), .RAM_BYTES(RAM_BYTES)) u_rvfi_cov (.*);

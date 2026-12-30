// Binds the assertions on the system on chip, and those on the RVFI port to its simulation top.
bind soc_top soc_sva #(.RAM_BYTES(RAM_BYTES)) u_soc_sva (.*);
bind soc_tb rvfi_sva #(.NRET(1)) u_rvfi_sva (.*);
bind soc_tb rvfi_off_sva #(.NRET(1), .RVFI_EN(RVFI_EN)) u_rvfi_off_sva (.*);

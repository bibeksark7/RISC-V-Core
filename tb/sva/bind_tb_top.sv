// Binds the assertions on the core's ports to the simulation top level, for
// every core. Signals connect by name.
bind tb_top irq_sva u_irq_sva (.*);
bind tb_top rvfi_sva #(.NRET(NRET)) u_rvfi_sva (.*);
bind tb_top rvfi_off_sva #(.NRET(NRET), .RVFI_EN(RVFI_EN)) u_rvfi_off_sva (.*);

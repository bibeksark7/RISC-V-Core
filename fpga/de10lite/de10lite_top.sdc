# Timing constraints of the DE10-Lite build (docs/spec.md, section 2.6).

# The 50 MHz oscillator. The PLL makes the 40 MHz clock of the system from it.
create_clock -name MAX10_CLK1_50 -period 20.000 [get_ports MAX10_CLK1_50]
derive_pll_clocks
derive_clock_uncertainty

# Asynchronous inputs. Each goes through two registers, and only the way to the first one is excluded.
set_false_path -from [get_ports {KEY[0]}] -to [get_registers key_meta_q]
set_false_path -to [get_registers locked_meta_q]

# Outputs for people, and a serial line with its own timing of 8.8 us for a bit.
set_false_path -to [get_ports {HEX0[*] HEX1[*] HEX2[*] HEX3[*] HEX4[*] HEX5[*] LEDR[*] GPIO[0]}]

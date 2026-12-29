# Trial compile of the core for the MAX 10 of the DE10-Lite.
# Run by scripts/fpga_core_trial.py in a folder of its own with every source file:
#   quartus_sh -t compile.tcl <MEMORY> <period in ns> <fitter seed> <optimization mode>
load_package flow

lassign $quartus(args) memory period seed mode

set sdc [open core_trial.sdc w]
puts $sdc "create_clock -name clk -period $period \[get_ports clk\]"
puts $sdc "derive_clock_uncertainty"
puts $sdc "set_false_path -from \[get_ports i_*\]"
puts $sdc "set_false_path -to \[get_ports o_*\]"
close $sdc

project_new core_trial -overwrite
set_global_assignment -name FAMILY "MAX 10"
set_global_assignment -name DEVICE 10M50DAF484C7G
set_global_assignment -name TOP_LEVEL_ENTITY core_trial_top
set_global_assignment -name NUM_PARALLEL_PROCESSORS 2
set_global_assignment -name SEED $seed
set_global_assignment -name OPTIMIZATION_MODE $mode
set_global_assignment -name SDC_FILE core_trial.sdc
foreach f [lsort [glob *.sv]] {
    set_global_assignment -name SYSTEMVERILOG_FILE $f
}
set_parameter -name MEMORY $memory
set_instance_assignment -name VIRTUAL_PIN ON -to i_*
set_instance_assignment -name VIRTUAL_PIN ON -to o_*

execute_module -tool map
execute_module -tool fit
project_close

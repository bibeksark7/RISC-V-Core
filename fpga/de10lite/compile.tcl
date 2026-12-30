# FPGA build for the DE10-Lite. Run by scripts/fpga_build.py in a folder of its own with every source file:
#   quartus_sh -t compile.tcl <fitter seed>
# program.hex, the contents of the RAM, becomes a part of the configuration file de10lite_top.sof.
load_package flow

lassign $quartus(args) seed

project_new de10lite_top -overwrite
set_global_assignment -name FAMILY "MAX 10"
set_global_assignment -name DEVICE 10M50DAF484C7G
set_global_assignment -name TOP_LEVEL_ENTITY de10lite_top
set_global_assignment -name NUM_PARALLEL_PROCESSORS 2
set_global_assignment -name SEED $seed
set_global_assignment -name SDC_FILE de10lite_top.sdc
foreach f [lsort [glob *.sv]] {
    set_global_assignment -name SYSTEMVERILOG_FILE $f
}
set_parameter -name RAM_INIT "program.hex"

# On a MAX 10, block RAM can only have contents after configuration in this mode.
set_global_assignment -name INTERNAL_FLASH_UPDATE_MODE "SINGLE IMAGE WITH ERAM"
# Every other pin of the board is left alone.
set_global_assignment -name RESERVE_ALL_UNUSED_PINS_WEAK_PULLUP "AS INPUT TRI-STATED WITH WEAK PULL-UP"
source pins.tcl

execute_module -tool map
execute_module -tool fit
execute_module -tool asm
project_close

# Timing of the DE10-Lite build in every corner, for scripts/fpga_build.py:
#   quartus_sta -t timing.tcl
# Writes timing.txt, one record per line with fields separated by "|", and reports of the tool.
project_open de10lite_top
create_timing_netlist
read_sdc
update_timing_netlist

set out [open timing.txt w]
file delete -force worst_setup.rpt worst_hold.rpt pulse_width.rpt

proc worst {args} {
    # Slack of the worst path, or "none".
    set slack none
    foreach_in_collection path [get_timing_paths -npaths 1 {*}$args] {
        set slack [get_path_info $path -slack]
    }
    return $slack
}

foreach_in_collection clock [get_clocks *] {
    puts $out "CLOCK|[get_clock_info $clock -period]|[get_clock_info $clock -name]"
}
foreach_in_collection corner [get_available_operating_conditions] {
    set_operating_conditions $corner
    update_timing_netlist
    set name [get_operating_conditions_info $corner -display_name]
    set pulse [report_min_pulse_width -nworst 1 -append -file pulse_width.rpt]
    puts $out "CORNER|$name|[worst -setup]|[worst -hold]|[worst -recovery]|[worst -removal]|[lindex $pulse 1]"
    foreach domain [get_clock_fmax_info] {
        puts $out "FMAX|$name|[lindex $domain 1]|[lindex $domain 0]"
    }
    foreach_in_collection path [get_timing_paths -setup -npaths 1] {
        puts $out "FROM|$name|[get_path_info $path -num_logic_levels]|[get_node_info -name [get_path_info $path -from]]"
        puts $out "TO|$name|[get_node_info -name [get_path_info $path -to]]"
    }
    report_timing -setup -npaths 1 -detail full_path -append -file worst_setup.rpt
    report_timing -hold -npaths 1 -detail full_path -append -file worst_hold.rpt
}
report_ucp -summary -file unconstrained.rpt
report_sdc -ignored -file ignored.rpt
close $out
delete_timing_netlist
project_close

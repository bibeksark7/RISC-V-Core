# Timing of the trial compile in every corner, for scripts/fpga_core_trial.py:
#   quartus_sta -t timing.tcl
# Writes timing.txt, one record per line with fields separated by "|", and the tool's own
# full reports of the worst paths to worst_setup.rpt and worst_hold.rpt.
project_open core_trial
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

proc points {out corner path} {
    puts $out "PATH|$corner|[get_path_info $path -slack]|[get_path_info $path -num_logic_levels]|[get_node_info -name [get_path_info $path -from]]|[get_node_info -name [get_path_info $path -to]]"
    foreach_in_collection point [get_path_info $path -arrival_points] {
        set node [get_point_info $point -node]
        set name [expr {$node eq "" ? "" : [get_node_info -name $node]}]
        puts $out "POINT|[get_point_info $point -total]|[get_point_info $point -incremental_delay]|[get_point_info $point -type]|$name"
    }
}

# Where a path can start. A group that is not in this build gives "none".
set groups {
    "data port response"  {dmem_rsp_*}
    "fetch response"      {imem_rsp_*}
    "block RAM"           {*ram_block*}
    "inside the core"     {inorder_core:u_core|*}
}

# Where a path can end.
set counters [get_registers {*u_csr_file|hpm_q*}]
set others [remove_from_collection [all_registers] $counters]

foreach_in_collection corner [get_available_operating_conditions] {
    set_operating_conditions $corner
    update_timing_netlist
    set name [get_operating_conditions_info $corner -display_name]
    set pulse [report_min_pulse_width -nworst 1 -append -file pulse_width.rpt]
    puts $out "CORNER|$name|[worst -setup]|[worst -hold]|[lindex $pulse 1]"
    foreach domain [get_clock_fmax_info] {
        puts $out "FMAX|$name|[lindex $domain 1]|[lindex $domain 2]"
    }
    foreach {group pattern} $groups {
        set from [get_keepers -nowarn $pattern]
        set slack [expr {[get_collection_size $from] ? [worst -setup -from $from] : "none"}]
        puts $out "FROM|$name|$group|$slack"
    }
    puts $out "TO|$name|performance counters|[worst -setup -to $counters]"
    puts $out "TO|$name|everything else|[worst -setup -to $others]"
    foreach_in_collection path [get_timing_paths -setup -npaths 1] { points $out $name $path }
    foreach_in_collection path [get_timing_paths -setup -npaths 1 -to $others] {
        points $out "$name, other" $path
    }
    report_timing -setup -npaths 1 -detail full_path -append -file worst_setup.rpt
    report_timing -hold -npaths 1 -detail full_path -append -file worst_hold.rpt
}
report_ucp -summary -file unconstrained.rpt
close $out
delete_timing_netlist
project_close

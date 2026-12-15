# Run inside the same LibreLane image with /route and /pdk mounted read-only.
# Change only the period. Retain extracted RC, derates and fixed 5 ns I/O delays.
set corner $::env(CORNER)
set top tt_um_chloe2312_event_control
set libdir /pdk/ihp-sg13cmos5l/libs.ref
set suffix [string range $corner 4 end]
set ram_suffix [string map {m40C m55C} $suffix]
set_cmd_units -time ns -capacitance pF -current mA -voltage V -resistance kOhm -distance um
define_corners $corner
read_liberty -corner $corner $libdir/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_${suffix}.lib
read_liberty -corner $corner $libdir/sg13cmos5l_sram/lib/RM_IHPSG13_1P_256x16_c2_bm_bist_${ram_suffix}.lib
read_verilog /route/54-openroad-fillinsertion/$top.nl.v
link_design $top
set f [open /route/57-openroad-stapostpnr/$corner/resolved.sdc r]
set template [read $f]
close $f
set period [expr {1000.0 / $::env(MHZ)}]
if {![regsub -- {-period 25\.0000} $template "-period $period" constraints]} {
    error "Expected the 40 MHz reference SDC"
}
set f [open /tmp/check.sdc w]
puts $f $constraints
close $f
read_sdc /tmp/check.sdc
read_spef -corner $corner /route/56-openroad-rcx/nom/$top.nom.spef
puts "SWEEP $corner $::env(MHZ) MHz"
report_worst_slack -max -digits 5
report_worst_slack -min -digits 5
report_checks -path_delay max -group_path_count 1 -format full_clock_expanded
exit

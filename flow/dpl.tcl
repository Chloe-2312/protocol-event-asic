# Derived from LibreLane scripts/openroad/common/dpl.tcl
# Copyright 2022 Efabless Corporation, Apache-2.0
# Local change: select OpenROAD's diamond search legalizer explicitly.
source $::env(SCRIPTS_DIR)/openroad/common/dpl_cell_pad.tcl
remove_fillers
# Distribute new hold buffers once before legalization, leaving SRAMs fixed.
if {[string match *-cts/* [string tolower $::env(CURRENT_ODB)]]} {
  log_cmd global_placement -skip_initial_place -density 0.69 -overflow 0.07 -routability_driven
}
log_cmd detailed_placement -use_diamond_legalizer -max_displacement [subst { $::env(PL_MAX_DISPLACEMENT_X) $::env(PL_MAX_DISPLACEMENT_Y) }]
if { [info exists ::env(PL_OPTIMIZE_MIRRORING)] && $::env(PL_OPTIMIZE_MIRRORING) } {
    optimize_mirroring
}
check_placement -verbose

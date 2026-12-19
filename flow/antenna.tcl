# Preserve legal locations when inserting diodes. Restore status before export.
set protected {}
foreach inst [[ord::get_db_block] getInsts] {
    if {[$inst getPlacementStatus] eq "PLACED"} {
        lappend protected $inst
        $inst setPlacementStatus FIRM
    }
}
puts "Retaining [llength $protected] placed instances during antenna repair"
log_cmd repair_antennas {*}$arg_list
foreach inst $protected { $inst setPlacementStatus PLACED }
check_placement -verbose

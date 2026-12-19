# Run by flow/route_antennas.tcl in a separate OpenROAD process. Lets repair_antennas choose the
# diodes on a copy of the database and lists them. The copy is not used further, because
# repair_antennas also rewrites the route plans of nets it does not repair.
read_db $::env(ANT_DB)
set block [ord::get_db_block]
set known [dict create]
foreach inst [$block getInsts] { dict set known [$inst getName] 1 }
repair_antennas {*}$::env(ANT_ARGS)
set f [open $::env(ANT_LIST) w]
foreach inst [$block getInsts] {
    if { [dict exists $known [$inst getName]] } { continue }
    foreach it [$inst getITerms] {
        set net [$it getNet]
        if { $net eq "NULL" || [$net getSigType] in {POWER GROUND} } { continue }
        lassign [$inst getLocation] x y
        puts $f [list [$net getName] [$inst getName] [[$inst getMaster] getName] [[$it getMTerm] getName] $x $y [$inst getOrient]]
    }
}
close $f

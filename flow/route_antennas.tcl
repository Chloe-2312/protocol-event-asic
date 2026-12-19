# Antenna repair after detailed routing. Replaces one repair_antennas call in LibreLane's drt.tcl.
#
# repair_antennas picks the diodes, but it also rewrites route plans. In this design the new plans
# led through full areas and detailed routing stalled. So the diodes are picked on a copy, and each
# repaired net keeps its original plan, plus a short link to its diode.
#
# If a net still violates after two rounds, more diodes do not help: a long Metal2 wire reaches the
# gate before the diodes connect. The longest Metal2 column at the failing gate then moves to
# Metal4, so the gate sees only short wires until the diodes are connected.

set ::ant_cell 7200
set ::ant_flow [file dirname [file normalize [info script]]]

proc ant_guide {net layer via x0 y0 x1 y1} {
    set tech [ord::get_db_tech]
    odb::Rect box $x0 $y0 $x1 $y1
    odb::dbGuide_create $net [$tech findLayer $layer] [$tech findLayer $via] box 0
}

proc ant_cells {net layer via x0 y0 x1 y1} {
    ant_guide $net $layer $via [expr {min($x0,$x1)}] [expr {min($y0,$y1)}] \
        [expr {max($x0,$x1)+$::ant_cell}] [expr {max($y0,$y1)+$::ant_cell}]
}

# Link a diode to the closest cell of the net's original plan.
proc ant_link {net plan x y} {
    set g $::ant_cell
    set dx [expr {$x/$g*$g}]
    set dy [expr {$y/$g*$g}]
    set best -1
    foreach r $plan {
        lassign $r layer via x0 y0 x1 y1
        set cx [expr {max($x0,min($dx,$x1-$g))}]
        set cy [expr {max($y0,min($dy,$y1-$g))}]
        set d [expr {abs($cx-$dx)+abs($cy-$dy)}]
        if { $best < 0 || $d < $best } { set best $d; set tx $cx; set ty $cy }
    }
    foreach c [list [list $dx $dy] [list $dx $ty] [list $tx $ty]] {
        lassign $c cx cy
        ant_cells $net Metal1 Metal2 $cx $cy $cx $cy
        ant_cells $net Metal2 Metal3 $cx $cy $cx $cy
    }
    ant_cells $net Metal2 Metal2 $dx $dy $dx $ty
    ant_cells $net Metal3 Metal3 $dx $ty $tx $ty
}

proc ant_plan {net} {
    set plan {}
    foreach gd [$net getGuides] {
        set b [$gd getBox]
        lappend plan [list [[$gd getLayer] getName] [[$gd getViaLayer] getName] [$b xMin] [$b yMin] [$b xMax] [$b yMax]]
    }
    return $plan
}

# Violating nets and their failing gate pins, from the antenna checker's report.
proc ant_violations {} {
    set file $::env(STEP_DIR)/antenna_violations.rpt
    check_antennas -report_file $file
    set found [dict create]
    set f [open $file]
    while { [gets $f line] >= 0 } {
        if { [regexp {^\s*Net:\s*(\S+)} $line -> net] } { continue }
        if { [regexp {^\s*Pin:\s*(\S+)/([^/\s]+)\s} $line -> inst pin] } { continue }
        if { [string match "*VIOLATED*" $line] } { dict set found $net $inst/$pin [list $inst $pin] }
    }
    close $f
    return $found
}

# Move the longest Metal2 column that ends at the failing pin to Metal4.
proc ant_lift {net inst pin} {
    set g $::ant_cell
    set block [ord::get_db_block]
    set b [[[$block findInst $inst] findITerm $pin] getBBox]
    set px [expr {([$b xMin]+[$b xMax])/2/$g*$g}]
    set py [expr {([$b yMin]+[$b yMax])/2/$g*$g}]
    set best NULL
    set len $g
    foreach gd [$net getGuides] {
        set b [$gd getBox]
        if { [[$gd getLayer] getName] ne "Metal2" || [[$gd getViaLayer] getName] ne "Metal2" || [$b xMin] != $px } { continue }
        if { [$b yMin] != $py && [$b yMax] != $py+$g } { continue }
        if { [$b yMax]-[$b yMin] > $len } { set best $gd; set len [expr {[$b yMax]-[$b yMin]}]; set y0 [$b yMin]; set y1 [expr {[$b yMax]-$g}] }
    }
    if { $best eq "NULL" } { return 0 }
    odb::dbGuide_destroy $best
    ant_cells $net Metal4 Metal4 $px $y0 $px $y1
    foreach y [list $y0 $y1] {
        ant_cells $net Metal3 Metal4 $px $y $px $y
        ant_cells $net Metal2 Metal3 $px $y $px $y
    }
    if { [$net getWire] ne "NULL" } { odb::dbWire_destroy [$net getWire] }
    puts "\[INFO\] Antennas: moved a [expr {$len/1000.0}] um Metal2 column of net [$net getName] to Metal4."
    return 1
}

# One round. Returns the number of nets changed.
proc ant_round {round diode_args} {
    set block [ord::get_db_block]
    set violations [ant_violations]
    if { $round > 2 } {
        set changed 0
        dict for {name pins} $violations {
            dict for {key p} $pins { incr changed [ant_lift [$block findNet $name] {*}$p] }
        }
        return $changed
    }
    set base $::env(STEP_DIR)/antenna-round-$round
    write_db $base.odb
    set ::env(ANT_DB) $base.odb
    set ::env(ANT_ARGS) $diode_args
    set ::env(ANT_LIST) $base-diodes.txt
    exec [info nameofexecutable] -no_splash -exit [file join $::ant_flow pick_diodes.tcl] > $base.log 2>@1
    file delete $base.odb

    return [install_diodes $base-diodes.txt $round]
}

proc install_diodes {filename round} {
    set block [ord::get_db_block]
    set plans [dict create]
    set count 0
    set f [open $filename]
    while { [gets $f line] >= 0 } {
        lassign $line name diode master pin x y orient
        set net [$block findNet $name]
        if { ![dict exists $plans $name] } {
            dict set plans $name [ant_plan $net]
            if { [$net getWire] ne "NULL" } { odb::dbWire_destroy [$net getWire] }
        }
        set inst [odb::dbInst_create $block [[ord::get_db] findMaster $master] $diode]
        $inst setOrient $orient
        $inst setLocation $x $y
        $inst setPlacementStatus PLACED
        $inst setSourceType TIMING
        [$inst findITerm $pin] connect $net
        foreach {term supply} {VPWR VPWR VDD VPWR VGND VGND VSS VGND} {
            set it [$inst findITerm $term]
            if { $it ne "NULL" } { $it connect [$block findNet $supply] }
        }
        ant_link $net [dict get $plans $name] $x $y
        incr count
    }
    close $f
    check_placement
    puts "\[INFO\] Antennas: round $round, $count diodes on [dict size $plans] nets, which keep their route plan."
    return $count
}

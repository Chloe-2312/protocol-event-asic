# Route critical feedthroughs on the existing placed nets; change no logical connections.
proc apply_routes {file} {
    set db [ord::get_db_block]
    set tech [ord::get_db_tech]
    foreach ln {Metal1 Metal2 Metal3 Metal4} {set layer($ln) [$tech findLayer $ln]}
    set fp [open $file rb]
    if {[file extension $file] eq ".gz"} {zlib push gunzip $fp}
    set count 0
    odb::dbWireEncoder enc
    while {[gets $fp line]>=0} {
        if {[regexp {^    - (\S+) \+ ROUTED (.*)} $line -> name path]} {
            set net [$db findNet $name]
            if {$net eq "NULL" || [$net getWire] ne "NULL"} {error "unexpected net $name"}
            set wire [odb::dbWire_create $net]
            enc begin $wire
            incr count
        } elseif {[regexp {^      NEW (.*)} $line -> path]} {
        } else {continue}
        set args [string trimright $path " ;"]
        enc newPath $layer([lindex $args 0]) ROUTED
        set x [lindex $args 2]; set y [lindex $args 3]
        if {[lindex $args 5] eq ")"} {
            enc addPoint $x $y [lindex $args 4]
            set args [lreplace $args 4 4]
        } else {
            enc addPoint $x $y
        }
        switch -- [lindex $args 5] {
            "(" {
                set a [lindex $args 6];set b [lindex $args 7]
                if {$a eq "*"} {set a $x}
                if {$b eq "*"} {set b $y}
                if {[llength $args]==10} {enc addPoint $a $b [lindex $args 8]} else {enc addPoint $a $b}
            }
            RECT {enc addRect {*}[lrange $args 7 10]}
            default {enc addTechVia [$tech findVia [lindex $args 5]]}
        }
        if {[string index $line end] eq ";"} {enc end}
    }
    close $fp
    puts "Applied $count routing constraints."
}

# The ECO and the guide locations are specific to this placement.
# Refuse to replay them against a changed floorplan or netlist.
proc constrain_corridors {} {
    set layout "$::env(STEP_DIR)/pre_route.def"
    write_def $layout
    set fingerprint [lindex [exec sha256sum $layout] 0]
    if {$fingerprint ne "ac8716623f364a10e6770849f45e84ee4ec992ec04fe4f6ed93b99a99a666388"} {
        error "Pre-route placement changed ($fingerprint). Regenerate the physical constraints."
    }
    install_diodes [file join $::ant_flow diode_placement.txt] initial
    apply_routes [file join $::ant_flow corridors.def.gz]
    source [file join $::ant_flow split_loads.tcl]
    # Cross clock leaf 161 on Metal4 between two Via3s, away from VPWR.
    apply_routes [file join $::ant_flow clock_crossing.def]
}
constrain_corridors

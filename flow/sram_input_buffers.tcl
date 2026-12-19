# Sourced by Project.FinalRepairDesign after repair_design and before legalization.
# Local change: put a strong buffer beside every SRAM input (and SRAM clock)
# whose driver is weak or far away. repair_design leaves such pins above the
# SRAM's input slew limit.
set ::sram_buffers 0
foreach inst [$::block getInsts] {
    if { ![string match RM_IHPSG13_* [[$inst getMaster] getName]] } { continue }
    set loads [dict create]
    foreach iterm [$inst getITerms] {
        set net [$iterm getNet]
        if { $net eq "NULL" || [[$iterm getMTerm] getIoType] ne "INPUT" } { continue }
        set driver [$net getFirstOutput]
        if { $driver eq "NULL" } { continue }
        set master [[[$driver getInst] getMaster] getName]
        if { [string match *tie* $master] } { continue }
        lassign [$iterm getAvgXY] ok px py
        lassign [$driver getAvgXY] ok2 dx dy
        set far [expr { abs($px-$dx) + abs($py-$dy) > 250 * $::dbu }]
        set strong [regexp {_(buf|inv)_(4|8|16)$} $master]
        if { $strong && !$far } { continue }
        dict lappend loads [$net getName] [list $iterm $px $py]
    }
    set upward [expr { [$inst getOrient] eq "MX" }]
    dict for {name pins} $loads {
        lassign [lindex $pins 0] iterm px py
        set names {}
        foreach p $pins { lappend names [get_pins "[$inst getName]/[[[lindex $p 0] getMTerm] getName]"] }
        set clock [string match *CLK* [[$iterm getMTerm] getName]]
        set cell [expr { $clock ? "sg13cmos5l_buf_8" : "sg13cmos5l_buf_4" }]
        # Spread the buffers over four rows so they do not block the SRAM pins.
        set step [expr { (12 + 12 * ($::sram_buffers % 4)) * $::dbu }]
        set y [expr { ($upward ? $py + $step : $py - $step) / double($::dbu) }]
        insert_buffer -load_pins $names -buffer_cell $cell \
            -location [list [expr { $px / double($::dbu) }] $y] -buffer_name sram_in
        incr ::sram_buffers
    }
}
puts "\[INFO\] Inserted $::sram_buffers buffers at SRAM inputs"

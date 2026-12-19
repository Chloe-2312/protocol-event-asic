set block [ord::get_db_block]
set db [ord::get_db]
set frozen {}
foreach inst [$block getInsts] {
 if {[$inst getPlacementStatus] eq "PLACED"} {
    $inst setPlacementStatus FIRM
    lappend frozen $inst
 }
}
set newbufs {}
# Use non-inverting branch buffers at the transition to remote sinks.
foreach {name threshold bx by drive} {
    clknet_leaf_83_clk_regs 1600 1600 450 8
    clknet_leaf_84_clk_regs 850 830 520 8
    clknet_leaf_161_clk_regs 1150 1235 376 8
    clknet_leaf_322_clk_regs 600 643 270 8
    net10537 250 260 304 4
    _13774_ 600 525 487 4
} {
 set n [$block findNet $name]
 if {$n eq "NULL"} {error "no $name"}
 set prefix split_$name
 set buf [odb::dbInst_create $block [$db findMaster sg13cmos5l_buf_$drive] ${prefix}_buf]
 $buf setLocation [expr {$bx*1000}] [expr {$by*1000}]
 $buf setPlacementStatus PLACED
 $buf setSourceType TIMING
 set fresh [odb::dbNet_create $block ${prefix}_branch]
 $fresh setSigType [$n getSigType]
 if {[$n getWire] ne "NULL"} {odb::dbWire_destroy [$n getWire]}
 set moving {}
 foreach t [$n getITerms] {
    if {[[$t getMTerm] getIoType] ne "INPUT"} continue
    lassign [[$t getInst] getLocation] x y
    if {($name eq "clknet_leaf_84_clk_regs") ? ($x < 1000*$threshold) : ($x >= 1000*$threshold)} {lappend moving $t}
 }
 foreach t $moving {$t disconnect; $t connect $fresh}
 [$buf findITerm A] connect $n
 [$buf findITerm X] connect $fresh
 foreach {term supply} {VPWR VPWR VDD VPWR VGND VGND VSS VGND} {
    set it [$buf findITerm $term]
    if {$it ne "NULL"} {$it connect [$block findNet $supply]}
 }
 puts "$name [llength $moving] sinks moved"
 lappend newbufs [list $buf $n $fresh]
}
detailed_placement -use_diamond_legalizer -max_displacement {940 450}
foreach inst $frozen {$inst setPlacementStatus PLACED}
check_placement -verbose
foreach triplet $newbufs {
 lassign $triplet buf n fresh
 set plan [ant_plan $n]
 foreach r $plan {ant_guide $fresh {*}$r}
 lassign [$buf getLocation] x y
 foreach nn [list $n $fresh] {ant_link $nn $plan $x $y}
 puts "Split at [$buf getName] $x $y"
}

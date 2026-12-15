# Pre-route setup comparison. NETLIST, STDCELL_LIB and SRAM_LIB are required.
read_liberty $::env(STDCELL_LIB)
read_liberty $::env(SRAM_LIB)
read_verilog $::env(NETLIST)
link_design tt_um_chloe2312_event_control
create_clock -name chip -period 50 [get_ports clk]
set_input_delay -clock chip 3 [get_ports {rst_n ena ui_in* uio_in*}]
set_output_delay -clock chip 3 [all_outputs]
set_load 0.02 [all_outputs]
report_checks -path_delay max -group_path_count 2 -format full_clock_expanded
report_worst_slack -max
exit

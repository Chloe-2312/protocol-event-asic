`default_nettype none
`timescale 1ns / 1ps
// Two copies of the same chip. One plays a peripheral, the other the controller.
module tb_pair;
    reg clk, rst_n, ena;
    reg [7:0] ui_a, uio_a, ui_b, uio_b;
    wire [7:0] uo_a, out_a, oe_a, uo_b, out_b, oe_b;
    initial begin $dumpfile("pair.fst"); $dumpvars(1, tb_pair); end
    tt_um_chloe2312_event_control a(.clk(clk),.rst_n(rst_n),.ena(ena),.ui_in(ui_a),.uo_out(uo_a),
        .uio_in(uio_a),.uio_out(out_a),.uio_oe(oe_a));
    tt_um_chloe2312_event_control b(.clk(clk),.rst_n(rst_n),.ena(ena),.ui_in(ui_b),.uo_out(uo_b),
        .uio_in(uio_b),.uio_out(out_b),.uio_oe(oe_b));
endmodule
`default_nettype wire

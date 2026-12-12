`default_nettype none
`timescale 1ns / 1ps

module tb;
    reg clk, rst_n, ena;
    reg [7:0] ui_in, uio_in;
    wire [7:0] uo_out, uio_out, uio_oe;

    initial begin
        $dumpfile("tb.fst");
        $dumpvars(0, tb);
    end

    tt_um_chloe2312_event_control user_project (
        .clk(clk), .rst_n(rst_n), .ena(ena),
        .ui_in(ui_in), .uo_out(uo_out),
        .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe)
    );
endmodule

`default_nettype wire

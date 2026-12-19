`default_nettype none
`timescale 1ns / 1ps

module tb #(
    parameter ARBITRATION = 6,
    parameter CHAINS = 1,
    parameter BATCH_DEPTH = 4,
    parameter PACKED_TASK_UPLOAD = 1
);
    reg clk, rst_n, ena;
    reg [7:0] ui_in, uio_in;
    wire [7:0] uo_out, uio_out, uio_oe;

    initial begin
        if (!$test$plusargs("nodump")) $dumpfile("tb.fst");
        if (!$test$plusargs("nodump")) $dumpvars(0, tb);
    end

`ifdef GL_TEST
    tt_um_chloe2312_event_control user_project (
`else
    tt_um_chloe2312_event_control #(
        .ARBITRATION(ARBITRATION), .CHAINS(CHAINS), .BATCH_DEPTH(BATCH_DEPTH), .PACKED_TASK_UPLOAD(PACKED_TASK_UPLOAD)
    ) user_project (
`endif
        .clk(clk), .rst_n(rst_n), .ena(ena),
        .ui_in(ui_in), .uo_out(uo_out),
        .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe)
    );
endmodule

`default_nettype wire

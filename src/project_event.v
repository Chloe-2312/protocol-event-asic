// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module tt_um_chloe2312_event_control #(
    // Submission configuration.  The options remain parameters so the
    // scheduler can still be compared against simpler baselines.
    parameter ARBITRATION = 6,
    parameter CHAINS = 1,
    parameter BATCH_DEPTH = 4,
    parameter PACKED_TASK_UPLOAD = 1,
    parameter ENGINES = 4,
    parameter RECORDER = 1
) (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena, clk, rst_n
);
    // Keep reset assertion immediate, but release the internal reset only
    // after two clocked stages.  This prevents an asynchronous ena/rst_n
    // transition from creating recovery/removal timing paths in the event
    // scheduler and protocol engine.
    wire external_reset_n = rst_n && ena;
    reg reset_release_meta, reset_release;
    always @(posedge clk or negedge external_reset_n) begin
        if (!external_reset_n) begin
            reset_release_meta <= 1'b0;
            reset_release <= 1'b0;
        end else begin
            reset_release_meta <= 1'b1;
            reset_release <= reset_release_meta;
        end
    end

    // The second synchronizer stage asserts asynchronously. Use its Q
    // directly so the raw external input has no parallel release path.
    wire reset_n = reset_release;
    wire miso, miso_oe, command_valid, packet_error, protocol_busy, capture_pending;
    wire [7:0] command, address, data;
    wire [31:0] response;
    wire [1:0] pulses;
    wire [3:0] engines_busy;

    forg_host_spi host_port (
        .clk(clk), .rst_n(reset_n), .cs_n(ui_in[2]), .sck(ui_in[3]), .mosi(ui_in[4]),
        .status(response), .miso(miso), .miso_oe(miso_oe), .valid(command_valid),
        .packet_error(packet_error), .command(command), .address(address), .data(data)
    );

    event_control_system #(
        .USE_SRAM(1), .ARBITRATION(ARBITRATION), .CHAINS(CHAINS), .BATCH_DEPTH(BATCH_DEPTH), .PACKED_TASK_UPLOAD(PACKED_TASK_UPLOAD),
        .ENGINES(ENGINES), .RECORDER(RECORDER)
    ) control (
        .clk(clk), .rst_n(reset_n), .part_present(ui_in[0]), .encoder_step(ui_in[1]), .action_ready(ui_in[5]),
        .command_valid(command_valid), .packet_error(packet_error), .command(command),
        .address(address), .data(data), .protocol_pins_in(uio_in), .protocol_pins_out(uio_out),
        .protocol_pins_oe(uio_oe), .protocol_busy(protocol_busy), .engines_busy(engines_busy), .pulses(pulses),
        .capture_pending(capture_pending), .response(response)
    );

    assign uo_out = reset_n ? {engines_busy[3:1],capture_pending,protocol_busy,(miso && miso_oe),pulses} : 8'b0;
    wire unused = &{ui_in[7:6],1'b0};
endmodule

`default_nettype wire

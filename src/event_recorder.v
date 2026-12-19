// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// Listens to the pins and stores one 32-bit entry per clock on which a selected
// signal changed: {time[19:0], signals[11:0]}. It has no output to the engines
// or the scheduler. Every signal passes the same two stages, so an entry shows
// all twelve at the same instant. One entry is forced each 2^20 clocks, so the
// host can rebuild longer times.
module event_recorder #(
    parameter USE_SRAM = 0,
    parameter ENGINES = 4
) (
    input  wire               clk, rst_n,
    input  wire [11:0]        signals,
    input  wire [ENGINES-1:0] engine_failed,
    input  wire               set_mask, start, stop, read,
    input  wire               circular, stop_on_failure,
    input  wire [11:0]        mask_value,
    input  wire [7:0]         read_index,
    output reg                running,
    output wire [31:0]        status,
    output reg                read_valid,
    output wire [31:0]        entry
);
    reg [11:0] meta, now, previous, mask;
    reg [19:0] clock_count;
    reg [8:0] count;
    reg [7:0] index;
    reg first, keep_latest, failure_stops, stopped_by_failure;
    reg [ENGINES-1:0] failed_before;

    wire full = count[8];
    wire event_seen = first || ((now ^ previous) & mask) != 0 || (&clock_count);
    wire store = running && event_seen && (!full || keep_latest);
    assign status = {running,stopped_by_failure,keep_latest,failure_stops,11'b0,count,index};

    event_sram_256x16 #(.USE_SRAM(USE_SRAM)) low (
        .clk(clk), .write(store && rst_n), .read(read && rst_n), .address(store ? index : read_index),
        .write_data({clock_count[3:0],now}), .byte_enable(2'b11), .read_data(entry[15:0])
    );
    event_sram_256x16 #(.USE_SRAM(USE_SRAM)) high (
        .clk(clk), .write(store && rst_n), .read(read && rst_n), .address(store ? index : read_index),
        .write_data(clock_count[19:4]), .byte_enable(2'b11), .read_data(entry[31:16])
    );

    always @(posedge clk) begin
        if (!rst_n) begin
            meta <= 0;
            now <= 0;
            previous <= 0;
            mask <= 12'hfff;
            clock_count <= 0;
            count <= 0;
            index <= 0;
            first <= 0;
            keep_latest <= 0;
            failure_stops <= 0;
            stopped_by_failure <= 0;
            failed_before <= 0;
            running <= 0;
            read_valid <= 0;
        end else begin
            meta <= signals;
            now <= meta;
            previous <= now;
            failed_before <= engine_failed;
            read_valid <= read;
            if (set_mask) mask <= mask_value;
            if (start) begin
                running <= 1;
                first <= 1;
                clock_count <= 0;
                count <= 0;
                index <= 0;
                keep_latest <= circular;
                failure_stops <= stop_on_failure;
                stopped_by_failure <= 0;
            end else if (running) begin
                clock_count <= clock_count + 1'b1;
                first <= 0;
                if (store) begin
                    index <= index + 1'b1;
                    if (!full) count <= count + 1'b1;
                end
                if (stop || (full && !keep_latest)) running <= 0;
                else if (failure_stops && (engine_failed & ~failed_before) != 0) begin
                    running <= 0;
                    stopped_by_failure <= 1;
                end
            end
        end
    end
endmodule

`default_nettype wire

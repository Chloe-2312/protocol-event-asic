// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module event_scheduler (
    input  wire        clk, rst_n,
    input  wire [31:0] position,
    input  wire        submit, release_i,
    input  wire [1:0]  host_slot,
    input  wire [15:0] task_id,
    input  wire [31:0] target, latest, width_cycles,
    input  wire        output_select, require_ready, action_ready,
    output wire [2:0]  host_state,
    output wire [15:0] host_id,
    output wire [31:0] host_start_position,
    output reg  [1:0]  pulses
);
    localparam [2:0] FREE=0, PENDING=1, RUNNING=2, COMPLETE=3,
                     EXPIRED=4, BLOCKED=5, CONFLICT=6;

    reg [2:0] state [0:3];
    reg [15:0] ids [0:3];
    reg [31:0] targets [0:3], limits [0:3], widths [0:3], starts [0:3];
    reg [3:0] outputs, ready_required;
    reg [31:0] remaining [0:1];
    reg [1:0] owner [0:1];

    // Each slot is checked in parallel.  The first eligible slot on each
    // output lane wins, while later eligible slots become BLOCKED and are
    // retried on a later position update.  This removes the old two-clock
    // per-slot scan from the task-start path.
    wire [31:0] target_distance [0:3];
    wire [31:0] limit_distance [0:3];
    reg [3:0] launch_mask, expire_mask, block_mask;
    reg [1:0] launch_lane;
    reg [1:0] launch_owner [0:1];
    reg lane_taken0, lane_taken1;

    genvar g;
    generate
        for (g = 0; g < 4; g = g + 1) begin : distance_terms
            assign target_distance[g] = position - targets[g];
            assign limit_distance[g] = position - limits[g];
        end
    endgenerate

    integer c;
    always @* begin
        launch_mask = 4'b0;
        expire_mask = 4'b0;
        block_mask = 4'b0;
        launch_lane = 2'b0;
        launch_owner[0] = 2'b0;
        launch_owner[1] = 2'b0;
        lane_taken0 = pulses[0];
        lane_taken1 = pulses[1];

        for (c = 0; c < 4; c = c + 1) begin
            if ((state[c] == PENDING || state[c] == BLOCKED) &&
                !target_distance[c][31]) begin
                if (!limit_distance[c][31] && limit_distance[c] != 0) begin
                    expire_mask[c] = 1'b1;
                end else if (!ready_required[c] || action_ready) begin
                    if (!outputs[c] && !lane_taken0) begin
                        launch_mask[c] = 1'b1;
                        launch_lane[0] = 1'b1;
                        launch_owner[0] = c;
                        lane_taken0 = 1'b1;
                    end else if (outputs[c] && !lane_taken1) begin
                        launch_mask[c] = 1'b1;
                        launch_lane[1] = 1'b1;
                        launch_owner[1] = c;
                        lane_taken1 = 1'b1;
                    end else begin
                        block_mask[c] = 1'b1;
                    end
                end
            end
        end
    end

    assign host_state = state[host_slot];
    assign host_id = state[host_slot] == FREE ? 16'b0 : ids[host_slot];
    assign host_start_position = starts[host_slot];

    integer i;
    always @(posedge clk) begin
        if (!rst_n) begin
            pulses <= 0;
            for (i=0; i<4; i=i+1) state[i] <= FREE;
        end else begin
            for (i=0; i<4; i=i+1) begin
                if (expire_mask[i]) begin
                    state[i] <= state[i] == BLOCKED ? CONFLICT : EXPIRED;
                end else if (launch_mask[i]) begin
                    state[i] <= RUNNING;
                    starts[i] <= position;
                end else if (block_mask[i]) begin
                    state[i] <= BLOCKED;
                end
            end

            for (i=0; i<2; i=i+1) begin
                if (launch_lane[i]) begin
                    pulses[i] <= 1;
                    remaining[i] <= widths[launch_owner[i]];
                    owner[i] <= launch_owner[i];
                end else if (pulses[i]) begin
                    if (remaining[i] == 1) begin
                        pulses[i] <= 0;
                        state[owner[i]] <= COMPLETE;
                    end else begin
                        remaining[i] <= remaining[i] - 1'b1;
                    end
                end
            end

            // Host commands take precedence over a scheduler update on the
            // same edge, preserving the existing submit/release interface.
            if (submit) begin
                state[host_slot] <= PENDING;
                ids[host_slot] <= task_id;
                targets[host_slot] <= target;
                limits[host_slot] <= latest;
                widths[host_slot] <= width_cycles;
                outputs[host_slot] <= output_select;
                ready_required[host_slot] <= require_ready;
                starts[host_slot] <= 0;
            end else if (release_i) begin
                state[host_slot] <= FREE;
            end
        end
    end
endmodule

`default_nettype wire

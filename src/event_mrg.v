// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// FPGA test fixture. The ASIC uses project_event.v as its top level.
module event_mrg (
    input  wire        clk, rst,
    input  wire        wb_cyc, wb_stb, wb_we,
    input  wire [8:0]  wb_adr,
    input  wire [31:0] wb_dat_w,
    input  wire [3:0]  wb_sel,
    output reg  [31:0] wb_dat_r,
    output reg         wb_ack
);
    localparam [8:0] COMMAND=0, RESPONSE=1, CONTROL=2, STATUS=3,
                     CAMERA_COUNT=4, CAMERA_POSITION=5, CAMERA_DELAY=6,
                     CAMERA_WIDTH=7, REJECT_COUNT=8;
    localparam [2:0] IDLE=0, APPROACH=1, START_PROBE=2, LEAD_IN=3,
                     CROSS_WINDOW=4, DRAIN=5, ALIGN=6;
    localparam [12:0] TARGET_POSITION=4200;

    wire request = wb_cyc && wb_stb && !wb_ack;
    wire write_word = request && wb_we && wb_sel == 4'b1111;
    wire write_control = write_word && wb_adr == CONTROL;
    wire reset_case = write_control && wb_dat_w[3];
    wire core_reset = rst || reset_case;

    reg [2:0] phase;
    // The FPGA fixture keeps a deterministic phase for its replay stimulus.
    // The ASIC scheduler checks its four task records in parallel; this
    // wrapper remains a separate fixture model for board-level validation.
    reg [2:0] scan_phase;
    reg done, stall_mode, variable_speed;
    wire running = phase != IDLE;
    wire launch_case = write_control && wb_dat_w[0] && !running && !done;
    wire start_probe = phase == START_PROBE;
    wire host_command = write_word && wb_adr == COMMAND && !running;

    reg [12:0] position;
    reg [4:0] divider;
    reg [14:0] probe_age;
    wire moving = phase == APPROACH || phase == CROSS_WINDOW;
    wire [4:0] period_end = variable_speed ? (position < 4100 ? 5'd23 : 5'd7) : 5'd15;
    wire encoder_step = moving && divider < 4;
    wire position_edge = moving && divider == 0;

    wire [31:0] response;
    wire protocol_busy;
    wire [7:0] pin_outputs, pin_enables;
    wire [1:0] pulses;
    wire master_scl = !pin_enables[7] || pin_outputs[7];
    wire master_sda = !pin_enables[0] || pin_outputs[0];
    reg previous_scl, previous_sda;
    reg receiving, held_low, ack_drive, ack_seen;
    reg [3:0] bit_count;
    reg [7:0] address_byte;
    wire scl = master_scl && !held_low;
    wire sda = master_sda && !ack_drive;

    event_control_system #(.ENGINES(1), .RECORDER(0)) control (
        .clk(clk), .rst_n(!core_reset), .part_present(1'b0),
        .encoder_step(encoder_step), .action_ready(1'b1),
        .command_valid(start_probe || host_command), .packet_error(1'b0),
        .command(start_probe ? 8'h14 : wb_dat_w[23:16]),
        .address(start_probe ? 8'h00 : wb_dat_w[15:8]),
        .data(start_probe ? 8'h00 : wb_dat_w[7:0]),
        .protocol_pins_in({scl, 6'b0, sda}), .protocol_pins_out(pin_outputs),
        .protocol_pins_oe(pin_enables), .protocol_busy(protocol_busy), .engines_busy(),
        .pulses(pulses), .capture_pending(), .response(response)
    );

    reg [1:0] previous_pulses;
    reg [31:0] cycle, target_cycle, rise_cycle;
    reg [31:0] camera_rises, reject_rises, rise_delay, pulse_width;
    reg [12:0] rise_position;
    reg busy_at_rise, previous_busy;

    always @(posedge clk) begin
        if (core_reset) begin
            phase <= IDLE;
            scan_phase <= 0;
            done <= 0;
            stall_mode <= 0;
            variable_speed <= 0;
            position <= 0;
            divider <= 0;
            probe_age <= 0;
        end else begin
            scan_phase <= scan_phase + 1'b1;
            if (moving) begin
                if (position_edge) position <= position + 1'b1;
                divider <= divider == period_end ? 5'b0 : divider + 1'b1;
            end
            if (phase == LEAD_IN || phase == CROSS_WINDOW || phase == DRAIN)
                probe_age <= probe_age + 1'b1;

            case (phase)
                IDLE: if (launch_case) begin
                    stall_mode <= wb_dat_w[1];
                    variable_speed <= wb_dat_w[2];
                    phase <= ALIGN;
                end
                ALIGN: if (scan_phase == 0) phase <= APPROACH;
                APPROACH: if (position == TARGET_POSITION-1'b1 && divider == period_end)
                    phase <= START_PROBE;
                START_PROBE: phase <= LEAD_IN;
                LEAD_IN: if (probe_age == 15'd6999) phase <= CROSS_WINDOW;
                CROSS_WINDOW: if (position == TARGET_POSITION+13'd6 && divider == period_end)
                    phase <= DRAIN;
                DRAIN: if (probe_age == 15'd21000) begin
                    phase <= IDLE;
                    done <= 1;
                end
                default: phase <= IDLE;
            endcase
        end
    end

    // This peer answers the demo's address byte. In the stalled run it holds
    // SCL low after the first falling edge, even after the master releases it.
    always @(posedge clk) begin
        if (core_reset) begin
            previous_scl <= 1;
            previous_sda <= 1;
            receiving <= 0;
            held_low <= 0;
            ack_drive <= 0;
            ack_seen <= 0;
            bit_count <= 0;
            address_byte <= 0;
        end else if (running) begin
            previous_scl <= scl;
            previous_sda <= sda;
            if (previous_sda && !sda && scl) begin
                receiving <= 1;
                bit_count <= 0;
                address_byte <= 0;
            end else if (!previous_sda && sda && scl) begin
                receiving <= 0;
            end
            if (receiving && previous_scl && !scl) begin
                if (stall_mode) held_low <= 1;
                else ack_drive <= bit_count == 8 && address_byte == 8'hA0;
            end
            if (receiving && !previous_scl && scl && bit_count < 9) begin
                bit_count <= bit_count + 1'b1;
                if (bit_count < 8) address_byte <= {address_byte[6:0], sda};
                else ack_seen <= !sda && ack_drive;
            end
        end
    end

    // Time stamps are measured on the FPGA clock. The registered output is
    // observed one edge after it changes, so subtract that edge from latency.
    always @(posedge clk) begin
        if (core_reset) begin
            previous_pulses <= 0;
            previous_busy <= 0;
            cycle <= 0;
            target_cycle <= 0;
            rise_cycle <= 0;
            camera_rises <= 0;
            reject_rises <= 0;
            rise_delay <= 0;
            pulse_width <= 0;
            rise_position <= 0;
            busy_at_rise <= 0;
        end else if (running) begin
            previous_pulses <= pulses;
            previous_busy <= protocol_busy;
            cycle <= cycle + 1'b1;
            if (position_edge && position == TARGET_POSITION-1'b1) target_cycle <= cycle;
            if (pulses[0] && !previous_pulses[0]) begin
                camera_rises <= camera_rises + 1'b1;
                if (camera_rises == 0) begin
                    rise_position <= position;
                    rise_cycle <= cycle;
                    rise_delay <= cycle - target_cycle - 1'b1;
                    busy_at_rise <= previous_busy;
                end
            end else if (!pulses[0] && previous_pulses[0] && camera_rises == 1) begin
                pulse_width <= cycle - rise_cycle;
            end
            if (pulses[1] && !previous_pulses[1]) reject_rises <= reject_rises + 1'b1;
        end
    end

    always @(posedge clk) begin
        if (rst) begin
            wb_ack <= 0;
            wb_dat_r <= 0;
        end else begin
            wb_ack <= request;
            if (request && !wb_we) begin
                case (wb_adr)
                    RESPONSE: wb_dat_r <= response;
                    STATUS: wb_dat_r <= {25'b0, held_low, ack_seen, |pin_enables,
                                         busy_at_rise, protocol_busy, done, running};
                    CAMERA_COUNT: wb_dat_r <= camera_rises;
                    CAMERA_POSITION: wb_dat_r <= {19'b0, rise_position};
                    CAMERA_DELAY: wb_dat_r <= rise_delay;
                    CAMERA_WIDTH: wb_dat_r <= pulse_width;
                    REJECT_COUNT: wb_dat_r <= reject_rises;
                    default: wb_dat_r <= 0;
                endcase
            end
        end
    end
endmodule

`default_nettype wire

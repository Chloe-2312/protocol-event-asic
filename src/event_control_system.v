// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module event_control_system #(
    parameter USE_SRAM = 0,
    parameter ARBITRATION = 6,
    parameter CHAINS = 1,
    parameter BATCH_DEPTH = 4,
    parameter PACKED_TASK_UPLOAD = 1,
    parameter ENGINES = 4,          // 1 to 4
    parameter RECORDER = 1
) (
    input  wire        clk, rst_n,
    input  wire        part_present, encoder_step, action_ready,
    input  wire        command_valid, packet_error,
    input  wire [7:0]  command, address, data,
    input  wire [7:0]  protocol_pins_in,
    output wire [7:0]  protocol_pins_out, protocol_pins_oe,
    output wire        protocol_busy,       // Engine 0.
    output wire [3:0]  engines_busy,
    output wire [1:0]  pulses,
    output reg         capture_pending,
    output reg  [31:0] response
);
    localparam [7:0] ENGINE_SELECT=8'h18, ENGINE_SUMMARY=8'h1e,
                     RECORD_MASK=8'h50, RECORD_START=8'h51, RECORD_STOP=8'h52,
                     RECORD_STATUS=8'h53, RECORD_READ=8'h54,
                     TASK_WRITE=8'h20, TASK_SUBMIT=8'h21, TASK_STATUS=8'h22,
                     TASK_RELEASE=8'h23, TASK_STARTED_AT=8'h24,
                     SET_STEP=8'h25, TASK_SUMMARY=8'h26,
                     BATCH_ARM=8'h27, BATCH_STATE=8'h28, BATCH_START=8'h29, BATCH_CLEAR=8'h2a,
                     CAPTURE_POSITION=8'h30, CAPTURE_STATUS=8'h31,
                     CAPTURE_ACK=8'h32, ENCODER_POSITION=8'h33;
    localparam [31:0] OK=32'hA5000000, BAD_PACKET=32'hA5000001,
                      BAD_COMMAND=32'hA5000002, BAD_ARGUMENT=32'hA5000003,
                      BUSY=32'hA5000004,
                      SLOT_OCCUPIED=32'hA5000006, INCOMPLETE=32'hA5000007;

    reg [1:0] part_sync, encoder_sync, ready_sync;
    reg [7:0] protocol_meta, protocol_sampled;
    reg part_previous, encoder_previous;
    reg [31:0] position, captured_position;
    reg [15:0] capture_sequence;
    reg capture_overrun;
    wire encoder_edge = encoder_sync[1] && !encoder_previous;
    wire part_edge = part_sync[1] && !part_previous;
    wire [31:0] next_position = position + {31'b0, encoder_edge};
    wire zero_args = address == 0 && data == 0;
    wire capture_ack = command_valid && command == CAPTURE_ACK && zero_args;

    reg [119:0] task_staging;
    reg [14:0] task_written;
    wire [31:0] staged_target = task_staging[47:16];
    wire [31:0] staged_latest = task_staging[79:48];
    wire [31:0] staged_width = task_staging[111:80];
    wire [31:0] window_span = staged_latest - staged_target;
    reg [15:0] step_budget;
    wire [11:0] states;
    wire parent_present;
    wire [1:0] parent = task_staging[115:114];
    wire linked = task_staging[116];
    wire on_failure = task_staging[117];
    wire valid_flags = task_staging[119:114] == 0 ||
                       (CHAINS && linked && task_staging[119:118] == 0 &&
                        parent != address[1:0] && parent_present);
    wire valid_task = !window_span[31] && staged_width != 0 && valid_flags;
    wire valid_slot_args = address < 4 && data == 0;
    wire [2:0] task_state;
    wire [15:0] task_id;
    wire [31:0] task_start_position;
    // Policy 4 alone accepts 1..4 for insert positions 0..3. Zero appends.
    wire valid_submit_args = valid_slot_args ||
                             (ARBITRATION == 4 && address < 4 && data <= 4);
    wire [1:0] insert_at = data[1:0] - 1'b1;
    wire submit_task = command_valid && command == TASK_SUBMIT && valid_submit_args &&
                       task_state == 0 && (&task_written) && valid_task;
    wire terminal_task = task_state == 3 || task_state == 4 || task_state == 6 || (CHAINS && task_state == 7);
    wire can_arm, batch_active, batch_locked, history_valid;
    wire [31:0] history_position, batch_status;
    wire arm_batch = command_valid && command == BATCH_ARM && can_arm;
    wire clear_batch = command_valid && command == BATCH_CLEAR && zero_args &&
                       batch_locked && !batch_active;
    wire release_task = !batch_locked && command_valid && command == TASK_RELEASE && valid_slot_args && terminal_task;

    // Commands 10-17 and 19-1D go to the selected engine, engine 0 after reset.
    reg [1:0] selected;
    wire engine_command = (command >= 8'h10 && command <= 8'h17) ||
                          (command >= 8'h19 && command <= 8'h1d);
    wire [31:0] slot_reply [0:3];
    wire [31:0] slot_late_reply [0:3];
    wire [7:0] slot_out [0:3];
    wire [7:0] slot_oe [0:3];
    wire [7:0] slot_owned [0:3];
    wire [2:0] slot_status [0:3];
    wire [3:0] slot_start, slot_busy, slot_late, slot_put, slot_get, slot_failed;
    wire [7:0] slot_peer;
    wire [31:0] slot_put_data, slot_get_data;
    wire [15:0] outbox_full, inbox_valid;
    wire [7:0] all_owned = slot_owned[0] | slot_owned[1] | slot_owned[2] | slot_owned[3];
    assign engines_busy = slot_busy;
    assign protocol_busy = slot_busy[0];
    assign protocol_pins_out = slot_out[0] | slot_out[1] | slot_out[2] | slot_out[3];
    assign protocol_pins_oe = slot_oe[0] | slot_oe[1] | slot_oe[2] | slot_oe[3];

    genvar e;
    generate
        for (e=0; e<4; e=e+1) begin : engines
            if (e < ENGINES) begin : present
                event_engine_slot #(.USE_SRAM(USE_SRAM), .ENGINES(ENGINES), .INDEX(e)) slot (
                    .clk(clk), .rst_n(rst_n), .command_valid(command_valid && engine_command && selected == e),
                    .command(command), .address(address), .data(data), .pins_in(protocol_sampled),
                    // Claims never overlap, so the other owners are all bits outside this mask.
                    .owned_by_others(all_owned & ~slot_owned[e]), .owned(slot_owned[e]),
                    .pins_out(slot_out[e]), .pins_oe(slot_oe[e]), .status(slot_status[e]),
                    .busy(slot_busy[e]), .start(slot_start[e]), .reply(slot_reply[e]),
                    .late_valid(slot_late[e]), .late_reply(slot_late_reply[e]),
                    .put(slot_put[e]), .get(slot_get[e]), .peer(slot_peer[2*e +: 2]),
                    .put_data(slot_put_data[8*e +: 8]), .get_data(slot_get_data[8*e +: 8]),
                    .outbox_full(outbox_full[4*e +: 4]), .inbox_valid(inbox_valid[4*e +: 4])
                );
                assign slot_failed[e] = slot_status[e] == 3 || slot_status[e] == 4;
            end else begin : absent
                assign slot_reply[e] = BAD_COMMAND;
                assign slot_late_reply[e] = 0;
                assign slot_out[e] = 0;
                assign slot_oe[e] = 0;
                assign slot_owned[e] = 0;
                assign slot_status[e] = 0;
                assign slot_busy[e] = 0;
                assign slot_start[e] = 0;
                assign slot_late[e] = 0;
                assign slot_put[e] = 0;
                assign slot_get[e] = 0;
                assign slot_failed[e] = 0;
                assign slot_peer[2*e +: 2] = 0;
                assign slot_put_data[8*e +: 8] = 0;
            end
        end
    endgenerate

    event_channels #(.ENGINES(4)) channels (
        .clk(clk), .rst_n(rst_n), .start(slot_start), .put(slot_put), .get(slot_get),
        .peer(slot_peer), .put_data(slot_put_data), .outbox_full(outbox_full),
        .inbox_valid(inbox_valid), .get_data(slot_get_data)
    );

    // The recorder sees the level on each wire: our output where we drive it,
    // otherwise the input. It only listens.
    wire record_running, record_read_valid;
    wire [31:0] record_status, record_entry;
    wire record_command = command_valid && RECORDER != 0;
    generate
        if (RECORDER) begin : recording
            event_recorder #(.USE_SRAM(USE_SRAM), .ENGINES(4)) recorder (
                .clk(clk), .rst_n(rst_n),
                .signals({action_ready,encoder_step,pulses,
                          (protocol_pins_out & protocol_pins_oe) | (protocol_pins_in & ~protocol_pins_oe)}),
                .engine_failed(slot_failed),
                .set_mask(record_command && command == RECORD_MASK && !record_running && address < 16),
                .mask_value({address[3:0],data}),
                .start(record_command && command == RECORD_START && address == 0 && data < 4),
                .circular(data[0]), .stop_on_failure(data[1]),
                .stop(record_command && command == RECORD_STOP && zero_args),
                .read(record_command && command == RECORD_READ && !record_running && data == 0),
                .read_index(address), .running(record_running), .status(record_status),
                .read_valid(record_read_valid), .entry(record_entry)
            );
        end else begin : no_recorder
            assign record_running = 0;
            assign record_status = 0;
            assign record_read_valid = 0;
            assign record_entry = 0;
        end
    endgenerate

    event_scheduler #(.ARBITRATION(ARBITRATION), .CHAINS(CHAINS), .BATCH_DEPTH(BATCH_DEPTH)) scheduler (
        .clk(clk), .rst_n(rst_n), .position(next_position),
        .submit(submit_task), .release_i(release_task), .host_slot(address[1:0]),
        .insert_at(insert_at), .step_budget(step_budget),
        .linked(linked), .parent(parent), .on_failure(on_failure),
        .batch_arm(arm_batch), .batch_clear(clear_batch),
        .batch_address(address), .batch_data(data), .can_arm(can_arm),
        .batch_active(batch_active), .batch_locked(batch_locked), .history_valid(history_valid),
        .batch_status(batch_status), .history_position(history_position),
        .parent_present(parent_present), .states(states),
        .task_id(task_staging[15:0]), .target(staged_target), .latest(staged_latest),
        .width_cycles(staged_width), .output_select(task_staging[112]),
        .require_ready(task_staging[113]), .action_ready(ready_sync[1]),
        .host_state(task_state), .host_id(task_id), .host_start_position(task_start_position),
        .pulses(pulses)
    );

    always @(posedge clk) begin
        if (!rst_n) begin
            part_sync <= 0;
            encoder_sync <= 0;
            ready_sync <= 0;
            protocol_meta <= 0;
            protocol_sampled <= 0;
            part_previous <= 0;
            encoder_previous <= 0;
            position <= 0;
            captured_position <= 0;
            capture_sequence <= 0;
            capture_pending <= 0;
            capture_overrun <= 0;
        end else begin
            part_sync <= {part_sync[0],part_present};
            encoder_sync <= {encoder_sync[0],encoder_step};
            ready_sync <= {ready_sync[0],action_ready};
            protocol_meta <= protocol_pins_in;
            protocol_sampled <= protocol_meta;
            part_previous <= part_sync[1];
            encoder_previous <= encoder_sync[1];
            position <= next_position;
            if (capture_ack) begin
                capture_pending <= 0;
                capture_overrun <= 0;
            end
            if (part_edge) begin
                if (!capture_pending || capture_ack) begin
                    captured_position <= next_position;
                    capture_sequence <= capture_sequence + 1'b1;
                    capture_pending <= 1;
                end else begin
                    capture_overrun <= 1;
                end
            end
        end
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            response <= OK;
            task_written <= 0;
            task_staging <= 0;
            selected <= 0;
            step_budget <= 0;
        end else if (packet_error) begin
            response <= BAD_PACKET;
        end else if (command_valid) begin
            response <= OK;
            case (command)
                0: if (!zero_args) response <= BAD_ARGUMENT;
                8'h10, 8'h11, 8'h12, 8'h13, 8'h14, 8'h15, 8'h16, 8'h17,
                8'h19, 8'h1a, 8'h1b, 8'h1c, 8'h1d: response <= slot_reply[selected];
                ENGINE_SELECT: begin
                    if (address >= ENGINES || data != 0) response <= BAD_ARGUMENT;
                    else selected <= address[1:0];
                end
                ENGINE_SUMMARY: begin
                    if (address >= 2 || data != 0) response <= BAD_ARGUMENT;
                    else if (address == 0)
                        response <= {14'b0,selected,1'b0,slot_status[3],1'b0,slot_status[2],
                                     1'b0,slot_status[1],1'b0,slot_status[0]};
                    else response <= {slot_owned[3],slot_owned[2],slot_owned[1],slot_owned[0]};
                end
                RECORD_MASK: begin
                    if (RECORDER == 0) response <= BAD_COMMAND;
                    else if (record_running) response <= BUSY;
                    else if (address >= 16) response <= BAD_ARGUMENT;
                end
                RECORD_START: begin
                    if (RECORDER == 0) response <= BAD_COMMAND;
                    else if (address != 0 || data >= 4) response <= BAD_ARGUMENT;
                end
                RECORD_STOP: begin
                    if (RECORDER == 0) response <= BAD_COMMAND;
                    else if (!zero_args) response <= BAD_ARGUMENT;
                end
                RECORD_STATUS: begin
                    if (RECORDER == 0) response <= BAD_COMMAND;
                    else if (!zero_args) response <= BAD_ARGUMENT;
                    else response <= record_status;
                end
                RECORD_READ: begin // The entry replaces this reply one clock later.
                    if (RECORDER == 0) response <= BAD_COMMAND;
                    else if (record_running) response <= BUSY;
                    else if (data != 0) response <= BAD_ARGUMENT;
                end
                TASK_WRITE: begin
                    if (address >= 15) response <= BAD_ARGUMENT;
                    else begin
                        task_staging[{address[3:0],3'b0} +: 8] <= data;
                        task_written[address[3:0]] <= 1;
                    end
                end
                8'h40, 8'h41, 8'h42, 8'h43, 8'h44, 8'h45, 8'h46: begin
                    if (PACKED_TASK_UPLOAD == 0) response <= BAD_COMMAND;
                    else begin
                        task_staging[{command[2:0],4'b0} +: 16] <= {data,address};
                        task_written[{command[2:0],1'b0} +: 2] <= 2'b11;
                    end
                end
                8'h47: begin
                    if (PACKED_TASK_UPLOAD == 0) response <= BAD_COMMAND;
                    else if (data != 0) response <= BAD_ARGUMENT;
                    else begin
                        task_staging[119:112] <= address;
                        task_written[14] <= 1;
                    end
                end
                BATCH_ARM: begin
                    if (BATCH_DEPTH == 0) response <= BAD_COMMAND;
                    else if (batch_locked) response <= BUSY;
                    else if (!can_arm) response <= BAD_ARGUMENT;
                end
                BATCH_STATE: begin
                    if (BATCH_DEPTH == 0) response <= BAD_COMMAND;
                    else if (address >= BATCH_DEPTH || data != 0) response <= BAD_ARGUMENT;
                    else response <= batch_status;
                end
                BATCH_START: begin
                    if (BATCH_DEPTH == 0) response <= BAD_COMMAND;
                    else if (!history_valid || data >= 4) response <= BAD_ARGUMENT;
                    else response <= history_position;
                end
                BATCH_CLEAR: begin
                    if (BATCH_DEPTH == 0) response <= BAD_COMMAND;
                    else if (batch_active) response <= BUSY;
                    else if (!clear_batch) response <= BAD_ARGUMENT;
                end
                SET_STEP: begin
                    if (ARBITRATION < 5) response <= BAD_COMMAND;
                    else if (states != 0) response <= BUSY;
                    else step_budget <= {address,data};
                end
                TASK_SUMMARY: begin
                    if (!CHAINS) response <= BAD_COMMAND;
                    else if (!zero_args) response <= BAD_ARGUMENT;
                    else response <= {20'b0,states};
                end
                TASK_SUBMIT: begin
                    if (!valid_submit_args) response <= BAD_ARGUMENT;
                    else if (task_state != 0) response <= SLOT_OCCUPIED;
                    else if (!(&task_written)) response <= INCOMPLETE;
                    else if (!valid_task) response <= BAD_ARGUMENT;
                    else task_written <= 0;
                end
                TASK_STATUS: begin
                    if (!valid_slot_args) response <= BAD_ARGUMENT;
                    else response <= {13'b0,task_state,task_id};
                end
                TASK_RELEASE: if (!release_task) response <= BAD_ARGUMENT;
                TASK_STARTED_AT: begin
                    if (!valid_slot_args || task_state == 0) response <= BAD_ARGUMENT;
                    else response <= task_start_position;
                end
                CAPTURE_POSITION: begin
                    if (!zero_args || !capture_pending) response <= BAD_ARGUMENT;
                    else response <= captured_position;
                end
                CAPTURE_STATUS: begin
                    if (!zero_args) response <= BAD_ARGUMENT;
                    else response <= {14'b0,capture_overrun,capture_pending,capture_sequence};
                end
                CAPTURE_ACK: if (!zero_args) response <= BAD_ARGUMENT;
                ENCODER_POSITION: begin
                    if (!zero_args) response <= BAD_ARGUMENT;
                    else response <= position;
                end
                default: response <= BAD_COMMAND;
            endcase
        end else if (slot_late[selected]) begin
            response <= slot_late_reply[selected];
        end else if (record_read_valid) begin
            response <= record_entry;
        end
    end
endmodule

`default_nettype wire

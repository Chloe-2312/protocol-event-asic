// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module event_control_system #(
    parameter USE_SRAM = 0,
    parameter ARBITRATION = 6,
    parameter CHAINS = 1,
    parameter BATCH_DEPTH = 4,
    parameter PACKED_TASK_UPLOAD = 1
) (
    input  wire        clk, rst_n,
    input  wire        part_present, encoder_step, action_ready,
    input  wire        command_valid, packet_error,
    input  wire [7:0]  command, address, data,
    input  wire [7:0]  protocol_pins_in,
    output wire [7:0]  protocol_pins_out, protocol_pins_oe,
    output wire        protocol_busy,
    output wire [1:0]  pulses,
    output reg         capture_pending,
    output reg  [31:0] response
);
    localparam [7:0] PROGRAM_BEGIN=8'h10, PROGRAM_LOW=8'h11, PROGRAM_HIGH=8'h12,
                     PROGRAM_COMMIT=8'h13, PROTOCOL_START=8'h14,
                     PROTOCOL_TIMEOUT=8'h15, PROTOCOL_STATUS=8'h16, PROTOCOL_OPEN_DRAIN=8'h17,
                     TASK_WRITE=8'h20, TASK_SUBMIT=8'h21, TASK_STATUS=8'h22,
                     TASK_RELEASE=8'h23, TASK_STARTED_AT=8'h24,
                     SET_STEP=8'h25, TASK_SUMMARY=8'h26,
                     BATCH_ARM=8'h27, BATCH_STATE=8'h28, BATCH_START=8'h29, BATCH_CLEAR=8'h2a,
                     CAPTURE_POSITION=8'h30, CAPTURE_STATUS=8'h31,
                     CAPTURE_ACK=8'h32, ENCODER_POSITION=8'h33;
    localparam [31:0] OK=32'hA5000000, BAD_PACKET=32'hA5000001,
                      BAD_COMMAND=32'hA5000002, BAD_ARGUMENT=32'hA5000003,
                      BUSY=32'hA5000004, BAD_UPLOAD=32'hA5000005,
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

    reg uploading, low_present, program_valid;
    reg [7:0] program_low;
    reg [8:0] word_count;
    reg [31:0] protocol_budget;
    reg [7:0] open_drain;
    wire expected_word = word_count < 9'd256 && address == word_count[7:0];
    wire write_program = command_valid && command == PROGRAM_HIGH && uploading &&
                         !protocol_busy && expected_word && low_present;
    wire start_protocol = command_valid && command == PROTOCOL_START && data == 0 &&
                          !protocol_busy && program_valid && {1'b0,address} < word_count &&
                          protocol_budget != 0;
    wire [2:0] protocol_status;
    wire [7:0] protocol_register, engine_pins_out, engine_pins_oe;
    assign protocol_pins_out = engine_pins_out & ~open_drain;
    assign protocol_pins_oe = engine_pins_oe & ~(engine_pins_out & open_drain);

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

    event_protocol_engine #(.USE_SRAM(USE_SRAM)) engine (
        .clk(clk), .rst_n(rst_n), .program_write(write_program), .program_address(address),
        .program_word({data,program_low}), .program_length(word_count),
        .start(start_protocol), .entry_point(address), .timeout_cycles(protocol_budget),
        .pins_in(protocol_sampled), .read_register(address[1:0]), .register_value(protocol_register),
        .pins_out(engine_pins_out), .pins_oe(engine_pins_oe), .status(protocol_status),
        .busy(protocol_busy)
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
            uploading <= 0;
            low_present <= 0;
            program_valid <= 0;
            word_count <= 0;
            protocol_budget <= 32'd20000;
            open_drain <= 0;
            step_budget <= 0;
        end else if (packet_error) begin
            response <= BAD_PACKET;
        end else if (command_valid) begin
            response <= OK;
            case (command)
                0: if (!zero_args) response <= BAD_ARGUMENT;
                PROGRAM_BEGIN: begin
                    if (!zero_args) response <= BAD_ARGUMENT;
                    else if (protocol_busy) response <= BUSY;
                    else begin
                        uploading <= 1;
                        low_present <= 0;
                        program_valid <= 0;
                        word_count <= 0;
                    end
                end
                PROGRAM_LOW: begin
                    if (!uploading || !expected_word || low_present) response <= BAD_UPLOAD;
                    else begin
                        program_low <= data;
                        low_present <= 1;
                    end
                end
                PROGRAM_HIGH: begin
                    if (!write_program) response <= BAD_UPLOAD;
                    else begin
                        low_present <= 0;
                        word_count <= word_count + 1'b1;
                    end
                end
                PROGRAM_COMMIT: begin
                    if (!zero_args) response <= BAD_ARGUMENT;
                    else if (!uploading || low_present || word_count == 0) response <= BAD_UPLOAD;
                    else begin
                        uploading <= 0;
                        program_valid <= 1;
                    end
                end
                PROTOCOL_START: begin
                    if (protocol_busy) response <= BUSY;
                    else if (!start_protocol) response <= BAD_ARGUMENT;
                end
                PROTOCOL_TIMEOUT: begin
                    if (protocol_busy) response <= BUSY;
                    else if (address >= 4) response <= BAD_ARGUMENT;
                    else protocol_budget[{address[1:0],3'b0} +: 8] <= data;
                end
                PROTOCOL_STATUS: begin
                    if (address >= 4 || data != 0) response <= BAD_ARGUMENT;
                    else response <= {3'b0,program_valid,uploading,protocol_status,7'b0,word_count,protocol_register};
                end
                PROTOCOL_OPEN_DRAIN: begin
                    if (protocol_busy) response <= BUSY;
                    else if (address != 0) response <= BAD_ARGUMENT;
                    else open_drain <= data;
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
        end
    end
endmodule

`default_nettype wire

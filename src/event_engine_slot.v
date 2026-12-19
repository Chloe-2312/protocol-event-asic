// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// One protocol engine with its program upload state, data memory and pins.
// Commands act only when this slot is selected, so the host can interleave
// uploads to several slots with task commands.
module event_engine_slot #(
    parameter USE_SRAM = 0,
    parameter ENGINES = 4,
    parameter INDEX = 0
) (
    input  wire        clk, rst_n,
    input  wire        command_valid,            // Already qualified by the selection.
    input  wire [7:0]  command, address, data,
    input  wire [7:0]  pins_in,
    input  wire [7:0]  owned_by_others,
    output reg  [7:0]  owned,
    output wire [7:0]  pins_out, pins_oe,        // Zero outside the owned pins.
    output wire [2:0]  status,
    output wire        busy, start,
    output reg  [31:0] reply,                    // Combinational reply to this command.
    output reg         late_valid,               // A data memory read has finished.
    output wire [31:0] late_reply,
    // Mailbox port.
    output wire        put, get,
    output wire [1:0]  peer,
    output wire [7:0]  put_data,
    input  wire [3:0]  outbox_full, inbox_valid,
    input  wire [7:0]  get_data
);
    localparam [7:0] PROGRAM_BEGIN=8'h10, PROGRAM_LOW=8'h11, PROGRAM_HIGH=8'h12,
                     PROGRAM_COMMIT=8'h13, PROTOCOL_START=8'h14, PROTOCOL_TIMEOUT=8'h15,
                     PROTOCOL_STATUS=8'h16, PROTOCOL_OPEN_DRAIN=8'h17, PIN_MAP=8'h19,
                     DATA_WRITE_0=8'h1a, DATA_WRITE_1=8'h1b, DATA_READ_0=8'h1c, DATA_READ_1=8'h1d;
    localparam [31:0] OK=32'hA5000000, BAD_COMMAND=32'hA5000002, BAD_ARGUMENT=32'hA5000003,
                      BUSY=32'hA5000004, BAD_UPLOAD=32'hA5000005;

    wire zero_args = address == 0 && data == 0;
    reg uploading, low_present, program_valid;
    reg [7:0] program_low, open_drain;
    reg [8:0] word_count;
    reg [31:0] budget;
    reg [2:0] rotation;
    wire expected_word = word_count < 9'd256 && address == word_count[7:0];
    wire write_program = command_valid && command == PROGRAM_HIGH && uploading &&
                         !busy && expected_word && low_present;
    assign start = command_valid && command == PROTOCOL_START && data == 0 &&
                   !busy && program_valid && {1'b0,address} < word_count && budget != 0;
    wire [7:0] register_value, logical_out, logical_oe;

    // Program pin p is package pin (p + rotation) mod 8.
    wire [15:0] in_twice = {pins_in,pins_in} >> rotation;
    wire [15:0] out_twice = {logical_out,logical_out} << rotation;
    wire [15:0] oe_twice = {logical_oe,logical_oe} << rotation;
    assign pins_out = out_twice[15:8] & ~open_drain & owned;
    assign pins_oe = oe_twice[15:8] & ~(out_twice[15:8] & open_drain) & owned;

    // The engine has priority on the data memory port. It can hold the port for
    // at most 256 consecutive stores, less than one host frame, so a waiting
    // host access always finishes before the next command arrives.
    wire engine_read, engine_write;
    wire [8:0] engine_address;
    wire [7:0] engine_write_data;
    wire [15:0] memory_out;
    wire host_write_command = command == DATA_WRITE_0 || command == DATA_WRITE_1;
    wire host_read_command = command == DATA_READ_0 || command == DATA_READ_1;
    wire host_request = command_valid && (host_write_command || (host_read_command && data == 0));
    reg host_waiting, late_bank;
    wire host_bank = command[0];                 // 1A/1C address bank 0, 1B/1D bank 1.
    wire host_go = (host_request || host_waiting) && !engine_read && !engine_write;
    wire bank = host_go ? host_bank : engine_address[8];
    wire [7:0] memory_write_data = host_go ? data : engine_write_data;
    event_sram_256x16 #(.USE_SRAM(USE_SRAM)) data_memory (
        .clk(clk),
        .write(rst_n && (engine_write || (host_go && host_write_command))),
        .read(rst_n && (engine_read || (host_go && host_read_command))),
        .address(host_go ? address : engine_address[7:0]),
        .write_data({2{memory_write_data}}), .byte_enable({bank,!bank}), .read_data(memory_out)
    );
    assign late_reply = {7'h68,late_bank,address,8'b0,late_bank ? memory_out[15:8] : memory_out[7:0]};

    event_protocol_engine #(.USE_SRAM(USE_SRAM), .ENGINES(ENGINES), .INDEX(INDEX)) engine (
        .clk(clk), .rst_n(rst_n), .program_write(write_program), .program_address(address),
        .program_word({data,program_low}), .program_length(word_count),
        .start(start), .entry_point(address), .timeout_cycles(budget),
        .pins_in(in_twice[7:0]), .read_register(address[1:0]), .register_value(register_value),
        .pins_out(logical_out), .pins_oe(logical_oe), .status(status), .busy(busy),
        .memory_read(engine_read), .memory_write(engine_write), .memory_address(engine_address),
        .memory_write_data(engine_write_data), .memory_read_data(memory_out),
        .put(put), .get(get), .peer(peer), .put_data(put_data),
        .outbox_full(outbox_full), .inbox_valid(inbox_valid), .get_data(get_data)
    );

    always @* begin
        reply = OK;
        case (command)
            PROGRAM_BEGIN:
                if (!zero_args) reply = BAD_ARGUMENT;
                else if (busy) reply = BUSY;
            PROGRAM_LOW: if (!uploading || !expected_word || low_present) reply = BAD_UPLOAD;
            PROGRAM_HIGH: if (!write_program) reply = BAD_UPLOAD;
            PROGRAM_COMMIT:
                if (!zero_args) reply = BAD_ARGUMENT;
                else if (!uploading || low_present || word_count == 0) reply = BAD_UPLOAD;
            PROTOCOL_START:
                if (busy) reply = BUSY;
                else if (!start) reply = BAD_ARGUMENT;
            PROTOCOL_TIMEOUT:
                if (busy) reply = BUSY;
                else if (address >= 4) reply = BAD_ARGUMENT;
            PROTOCOL_STATUS:
                if (address >= 4 || data != 0) reply = BAD_ARGUMENT;
                else reply = {3'b0,program_valid,uploading,status,7'b0,word_count,register_value};
            PROTOCOL_OPEN_DRAIN:
                if (busy) reply = BUSY;
                else if (address != 0) reply = BAD_ARGUMENT;
            PIN_MAP:
                if (busy) reply = BUSY;
                else if (address >= 8 || (data & owned_by_others) != 0) reply = BAD_ARGUMENT;
            DATA_WRITE_0, DATA_WRITE_1: reply = OK;
            DATA_READ_0, DATA_READ_1: reply = data != 0 ? BAD_ARGUMENT : BUSY;
            default: reply = BAD_COMMAND;
        endcase
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            uploading <= 0;
            low_present <= 0;
            program_valid <= 0;
            word_count <= 0;
            budget <= 32'd20000;
            open_drain <= 0;
            rotation <= 0;
            owned <= INDEX == 0 ? 8'hff : 8'h00;
            host_waiting <= 0;
            late_valid <= 0;
            late_bank <= 0;
        end else begin
            host_waiting <= (host_request || host_waiting) && !host_go;
            late_valid <= host_go && host_read_command;
            if (host_go) late_bank <= host_bank;
            if (command_valid && reply == OK) begin
                case (command)
                    PROGRAM_BEGIN: begin
                        uploading <= 1;
                        low_present <= 0;
                        program_valid <= 0;
                        word_count <= 0;
                    end
                    PROGRAM_LOW: begin
                        program_low <= data;
                        low_present <= 1;
                    end
                    PROGRAM_HIGH: begin
                        low_present <= 0;
                        word_count <= word_count + 1'b1;
                    end
                    PROGRAM_COMMIT: begin
                        uploading <= 0;
                        program_valid <= 1;
                    end
                    PROTOCOL_TIMEOUT: budget[{address[1:0],3'b0} +: 8] <= data;
                    PROTOCOL_OPEN_DRAIN: open_drain <= data;
                    PIN_MAP: begin
                        owned <= data;
                        rotation <= address[2:0];
                    end
                    default: begin end
                endcase
            end
        end
    end
endmodule

`default_nettype wire

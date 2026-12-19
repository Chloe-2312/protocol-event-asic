// SPDX-License-Identifier: Apache-2.0
// Instruction execution adapted from the vendored FoRG protocol_engine.v.
// See third_party/forg for the original source identity and license.
`default_nettype none

module event_protocol_engine #(
    parameter USE_SRAM = 0,
    parameter ENGINES = 4,
    parameter INDEX = 0
) (
    input  wire        clk, rst_n,
    input  wire        program_write,
    input  wire [7:0]  program_address,
    input  wire [15:0] program_word,
    input  wire [8:0]  program_length,
    input  wire        start,
    input  wire [7:0]  entry_point,
    input  wire [31:0] timeout_cycles,
    input  wire [7:0]  pins_in,
    input  wire [1:0]  read_register,
    output wire [7:0]  register_value,
    output reg  [7:0]  pins_out,
    output wire [7:0]  pins_oe,
    output reg  [2:0]  status,
    output wire        busy,
    // Data memory: two banks of 256 bytes. Read data arrive one clock later.
    output wire        memory_read, memory_write,
    output wire [8:0]  memory_address,
    output wire [7:0]  memory_write_data,
    input  wire [15:0] memory_read_data,
    // Mailboxes to and from the other engines.
    output wire        put, get,
    output wire [1:0]  peer,
    output wire [7:0]  put_data,
    input  wire [3:0]  outbox_full, inbox_valid,
    input  wire [7:0]  get_data
);
    localparam [2:0] IDLE=0, EXECUTING=1, COMPLETE=2, FAULT=3, TIMEOUT=4;

    wire [15:0] instruction;
    reg [8:0] pc;
    reg [7:0] registers [0:3];
    reg [7:0] wait_count, direction;
    reg [31:0] remaining;

    wire [3:0] opcode = instruction[15:12];
    wire [1:0] rd = instruction[11:10];
    wire [1:0] rs = instruction[9:8];
    wire [7:0] immediate = instruction[7:0];
    wire branch_taken = opcode == 4'h2 || (opcode == 4'h6 && registers[rd] != 0);
    wire [8:0] next_pc = branch_taken ? {1'b0, immediate} : pc + 1'b1;

    // Opcode F with a zero immediate is NOP. Other immediates extend it:
    // 1b LD, 2b ST (bit 0 bank, bit 1 post-increment), 3n PUT, 4n GET, 50 CHK,
    // 6m SFT (bit 0 CPHA, bit 1 CPOL, bit 2 controller, bit 3 LSB first).
    wire extended = opcode == 4'hf && immediate != 0;
    wire is_load = extended && immediate[7:2] == 6'b000100;
    wire is_store = extended && immediate[7:2] == 6'b001000;
    wire is_put = extended && immediate[7:2] == 6'b001100;
    wire is_get = extended && immediate[7:2] == 6'b010000;
    wire is_check = extended && immediate == 8'h50;
    wire is_shift = extended && immediate[7:4] == 4'h6;
    wire [2:0] engine_count = ENGINES[2:0];
    wire [1:0] own_index = INDEX[1:0];
    wire bad_peer = {1'b0,peer} >= engine_count || peer == own_index;
    wire bad_extension = extended && !(is_load || is_store || is_check) &&
                         (!(is_put || is_get) || bad_peer) && (!is_shift || rd == rs);
    reg load_waiting;

    wire fault = pc >= program_length || opcode == 4'he || bad_extension;
    wire active = busy && wait_count == 0 && !fault && opcode != 4'hd && remaining != 1;

    // SFT exchanges one byte on program pins 0 to 3 (MOSI, SCK, MISO, CS_n).
    // The received bits replace the sent ones in Rd. As a controller it makes
    // SCK with a half period of Rs + 3 clocks. As a target it follows SCK, ends
    // early if CS_n is high, and returns the number of bits received in Rs.
    // CS_n itself and all pin directions stay under program control.
    reg shifting, clock_before;
    reg [4:0] shift_count;                       // Clock edges made, or bits received.
    reg [8:0] shift_wait;
    reg [1:0] sample_delay;                      // Matches the two input synchronizer stages.
    wire shift_phase = immediate[0], shift_polarity = immediate[1];
    wire shift_controller = immediate[2], shift_reversed = immediate[3];
    wire shift_active = active && is_shift;
    wire [8:0] shift_half = {1'b0,registers[rs]} + 9'd2;
    wire made_edge = shifting && shift_wait == 0 && !shift_count[4];
    wire made_sample = made_edge && (shift_count[0] == shift_phase);
    wire seen_edge = pins_in[1] != clock_before;
    wire seen_sample = seen_edge && ((pins_in[1] != shift_polarity) != shift_phase);
    wire deselected = pins_in[3];
    wire shift_sample = shift_controller ? sample_delay[1] : seen_sample && !deselected;
    wire shift_change = !shifting || (shift_controller ? made_edge && !made_sample :
                                                        seen_edge && !seen_sample);
    wire shift_input = shift_controller ? pins_in[2] : pins_in[0];
    wire [7:0] shifted = shift_reversed ? {shift_input,registers[rd][7:1]} :
                                          {registers[rd][6:0],shift_input};
    wire shift_output = shift_reversed ? registers[rd][0] : registers[rd][7];
    wire shift_done = shift_controller ? shift_count[4] && sample_delay == 0 :
                      deselected || (seen_sample && shift_count[2:0] == 7);

    wire stall = (is_load && !load_waiting) || (is_put && outbox_full[peer]) ||
                 (is_get && !inbox_valid[peer]) || (is_shift && !shift_done);
    wire execute = active && !stall;
    assign peer = immediate[1:0];
    assign put = execute && is_put;
    assign get = execute && is_get;
    assign put_data = registers[rd];
    assign memory_read = active && is_load && !load_waiting;
    assign memory_write = execute && is_store;
    assign memory_address = {immediate[0],registers[rs]};
    assign memory_write_data = registers[rd];
    wire [7:0] fetch_address = start ? entry_point : next_pc[7:0];
    wire write_instruction = rst_n && program_write;
    wire read_instruction = rst_n && !program_write && (start || (execute && next_pc < program_length));
    assign busy = status == EXECUTING;
    assign pins_oe = busy && rst_n ? direction : 8'b0;
    assign register_value = registers[read_register];

    // The host writes while idle. Both implementations hold the output until a read,
    // so a WAIT instruction can keep the fetched word for several clocks.
    event_sram_256x16 #(.USE_SRAM(USE_SRAM)) program_memory (
        .clk(clk), .write(write_instruction), .read(read_instruction),
        .address(write_instruction ? program_address : fetch_address),
        .write_data(program_word), .byte_enable(2'b11), .read_data(instruction)
    );

    integer i;
    always @(posedge clk) begin
        clock_before <= pins_in[1];
        if (!rst_n || start) begin
            pc <= start && rst_n ? {1'b0, entry_point} : 9'b0;
            status <= start && rst_n ? EXECUTING : IDLE;
            remaining <= start && rst_n ? timeout_cycles : 32'b0;
            wait_count <= 0;
            load_waiting <= 0;
            shifting <= 0;
            shift_count <= 0;
            shift_wait <= 0;
            sample_delay <= 0;
            direction <= 0;
            pins_out <= 0;
            for (i=0; i<4; i=i+1) registers[i] <= 0;
        end else if (busy) begin
            if (wait_count == 0 && fault) begin
                status <= FAULT;
            end else if (wait_count == 0 && opcode == 4'hd) begin
                status <= COMPLETE;
            end else if (remaining == 1) begin
                status <= TIMEOUT;
            end else begin
                remaining <= remaining - 1'b1;
                if (shift_active) begin
                    shifting <= !shift_done;
                    if (shift_sample) registers[rd] <= shifted;
                    if (shift_change && !shift_done) begin
                        if (shift_controller) pins_out[0] <= shift_output;
                        else pins_out[2] <= shift_output;
                    end
                    sample_delay <= {sample_delay[0],shift_controller && made_sample};
                    if (shift_done) shift_count <= 0;
                    else if (shift_controller ? made_edge : shift_sample) shift_count <= shift_count + 1'b1;
                    if (shift_controller) begin
                        if (!shifting) pins_out[1] <= shift_polarity;
                        else if (made_edge) pins_out[1] <= !pins_out[1];
                        shift_wait <= !shifting || made_edge ? shift_half : shift_wait - 1'b1;
                    end else if (shift_done)
                        registers[rs] <= deselected ? {5'b0,shift_count[2:0]} : 8'd8;
                end
                if (wait_count != 0) begin
                    wait_count <= wait_count - 1'b1;
                end else if (stall) begin
                    load_waiting <= is_load;
                end else begin
                    load_waiting <= 0;
                    pc <= next_pc;
                    case (opcode)
                        4'h0: pins_out <= immediate;
                        4'h1: wait_count <= immediate;
                        4'h3: registers[rd] <= pins_in;
                        4'h4: registers[rd] <= immediate;
                        4'h5: registers[rd] <= registers[rs];
                        4'h7: registers[rd] <= {1'b0, registers[rd][7:1]};
                        4'h8: registers[rd] <= {registers[rd][6:0], 1'b0};
                        4'h9: pins_out <= registers[rd];
                        4'ha: direction <= immediate;
                        4'hb: registers[rd] <= registers[rd] & immediate;
                        4'hc: registers[rd] <= registers[rd] + immediate;
                        4'hf: begin
                            if ((is_load || is_store) && immediate[1])
                                registers[rs] <= registers[rs] + 1'b1;
                            if (is_load) // The loaded byte wins if Rd is also the pointer.
                                registers[rd] <= immediate[0] ? memory_read_data[15:8] : memory_read_data[7:0];
                            if (is_get) registers[rd] <= get_data;
                            if (is_check) registers[rd] <= {outbox_full,inbox_valid};
                        end
                        default: begin end // Branch targets and NOP are handled by next_pc.
                    endcase
                end
            end
        end
    end
endmodule

`default_nettype wire

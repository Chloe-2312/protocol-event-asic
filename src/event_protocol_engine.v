// SPDX-License-Identifier: Apache-2.0
// Instruction execution adapted from the vendored FoRG protocol_engine.v.
// See third_party/forg for the original source identity and license.
`default_nettype none

module event_protocol_engine #(
    parameter USE_SRAM = 0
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
    output wire        busy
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
    wire fault = pc >= program_length || opcode == 4'he;
    wire execute = busy && wait_count == 0 && !fault && opcode != 4'hd && remaining != 1;
    wire [7:0] fetch_address = start ? entry_point : next_pc[7:0];
    wire write_instruction = rst_n && program_write;
    wire read_instruction = rst_n && !program_write && (start || (execute && next_pc < program_length));
    assign busy = status == EXECUTING;
    assign pins_oe = busy && rst_n ? direction : 8'b0;
    assign register_value = registers[read_register];

    // The host writes while idle. Both implementations hold the output until a read,
    // so a WAIT instruction can keep the fetched word for several clocks.
    generate
        if (USE_SRAM) begin : asic_program
            RM_IHPSG13_1P_256x16_c2_bm_bist sram (
                .A_CLK(clk), .A_MEN(write_instruction || read_instruction),
                .A_WEN(write_instruction), .A_REN(read_instruction),
                .A_ADDR(write_instruction ? program_address : fetch_address),
                .A_DIN(program_word), .A_DLY(1'b1), .A_DOUT(instruction), .A_BM(16'hffff),
                .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
                .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(8'b0),
                .A_BIST_DIN(16'b0), .A_BIST_BM(16'b0)
            );
        end else begin : portable_program
            reg [15:0] program_memory [0:255];
            reg [15:0] fetched_word;
            assign instruction = fetched_word;

            always @(posedge clk) begin
                if (write_instruction)
                    program_memory[program_address] <= program_word;
                else if (read_instruction)
                    fetched_word <= program_memory[fetch_address];
            end
        end
    endgenerate

    integer i;
    always @(posedge clk) begin
        if (!rst_n || start) begin
            pc <= start && rst_n ? {1'b0, entry_point} : 9'b0;
            status <= start && rst_n ? EXECUTING : IDLE;
            remaining <= start && rst_n ? timeout_cycles : 32'b0;
            wait_count <= 0;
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
                if (wait_count != 0) begin
                    wait_count <= wait_count - 1'b1;
                end else begin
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
                        default: begin end // Branch targets and NOP are handled by next_pc.
                    endcase
                end
            end
        end
    end
endmodule

`default_nettype wire

// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// One 256x16 single-port memory: the IHP macro on the ASIC, registers elsewhere.
// The output holds its last value until the next read. A write leaves it unchanged.
module event_sram_256x16 #(
    parameter USE_SRAM = 0
) (
    input  wire        clk, write, read,
    input  wire [7:0]  address,
    input  wire [15:0] write_data,
    input  wire [1:0]  byte_enable,
    output wire [15:0] read_data
);
    generate
        if (USE_SRAM) begin : asic
            RM_IHPSG13_1P_256x16_c2_bm_bist sram (
                .A_CLK(clk), .A_MEN(write || read), .A_WEN(write), .A_REN(read && !write),
                .A_ADDR(address), .A_DIN(write_data), .A_DLY(1'b1), .A_DOUT(read_data),
                .A_BM({{8{byte_enable[1]}},{8{byte_enable[0]}}}),
                .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
                .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(8'b0),
                .A_BIST_DIN(16'b0), .A_BIST_BM(16'b0)
            );
        end else begin : portable
            reg [15:0] memory [0:255];
            reg [15:0] fetched;
            assign read_data = fetched;
            always @(posedge clk) begin
                if (write) begin
                    if (byte_enable[0]) memory[address][7:0] <= write_data[7:0];
                    if (byte_enable[1]) memory[address][15:8] <= write_data[15:8];
                end else if (read) fetched <= memory[address];
            end
        end
    endgenerate
endmodule

`default_nettype wire

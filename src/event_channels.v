// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// One-byte mailboxes between protocol engines, one for every ordered pair.
// Each box has a single writer and a single reader, so engines never compete
// for one. Vectors are indexed by engine, then by the other engine.
module event_channels #(
    parameter ENGINES = 4
) (
    input  wire                 clk, rst_n,
    input  wire [ENGINES-1:0]   start,           // Discards bytes this engine left unread.
    input  wire [ENGINES-1:0]   put, get,
    input  wire [2*ENGINES-1:0] peer,
    input  wire [8*ENGINES-1:0] put_data,
    output wire [4*ENGINES-1:0] outbox_full,     // [4*s + d]: s cannot send to d yet.
    output wire [4*ENGINES-1:0] inbox_valid,     // [4*d + s]: d has a byte from s.
    output wire [8*ENGINES-1:0] get_data
);
    wire [7:0] box [0:15];
    wire [15:0] full;                            // [4*s + d]

    genvar s, d;
    generate
        for (s=0; s<4; s=s+1) begin : sender
            for (d=0; d<4; d=d+1) begin : receiver
                if (s < ENGINES && d < ENGINES && s != d) begin : mailbox
                    reg occupied;
                    reg [7:0] value;
                    wire store = put[s] && peer[2*s +: 2] == d;
                    wire take = get[d] && peer[2*d +: 2] == s;
                    always @(posedge clk) begin
                        if (!rst_n || start[s]) occupied <= 0;
                        else if (store) occupied <= 1;
                        else if (take) occupied <= 0;
                        if (store) value <= put_data[8*s +: 8];
                    end
                    assign full[4*s+d] = occupied;
                    assign box[4*s+d] = value;
                end else begin : absent
                    assign full[4*s+d] = 0;
                    assign box[4*s+d] = 0;
                end
            end
        end
        for (d=0; d<ENGINES; d=d+1) begin : port
            assign outbox_full[4*d +: 4] = full[4*d +: 4];
            assign inbox_valid[4*d +: 4] = {full[12+d],full[8+d],full[4+d],full[d]};
            assign get_data[8*d +: 8] = box[{peer[2*d +: 2],2'b0} + d];
        end
    endgenerate
endmodule

`default_nettype wire

/* Copyright (c) 2026 Chloe-2312. SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
// SPI mode 0, MSB first. Each CS frame must contain exactly 32 clocks.
// CS/SCK/MOSI are synchronized; require >=4 chip clocks per half SCK and CS gap.
module forg_host_spi(
    input wire clk,rst_n,cs_n,sck,mosi,
    input wire [31:0] status,
    output wire miso,miso_oe,
    output reg valid,packet_error,
    output reg [7:0] command,address,data
);
    reg [1:0] cs_sync,sck_sync,mosi_sync;
    reg cs_prev,sck_prev;
    reg [31:0] rx,tx;
    reg [5:0] count;
    reg overflow;
    wire select_edge=cs_prev && !cs_sync[1];
    wire release_edge=!cs_prev && cs_sync[1];
    wire rise=!sck_prev && sck_sync[1];
    wire fall=sck_prev && !sck_sync[1];
    function [7:0] crc24;
        input [23:0] bits;
        integer i;
        reg [7:0] crc;
        begin
            crc=0;
            for(i=23;i>=0;i=i-1)
                crc=(crc<<1)^((crc[7]^bits[i]) ? 8'h07 : 8'h00);
            crc24=crc;
        end
    endfunction
    assign miso=tx[31];
    assign miso_oe=rst_n && !cs_sync[1];
    always @(posedge clk) begin
        if(!rst_n) begin
            cs_sync<=3; sck_sync<=0; mosi_sync<=0; cs_prev<=1; sck_prev<=0;
            rx<=0;tx<=0;count<=0;overflow<=0;valid<=0;packet_error<=0;
            command<=0;address<=0;data<=0;
        end else begin
            cs_sync<={cs_sync[0],cs_n};sck_sync<={sck_sync[0],sck};mosi_sync<={mosi_sync[0],mosi};
            cs_prev<=cs_sync[1];sck_prev<=sck_sync[1];valid<=0;packet_error<=0;
            if(select_edge) begin rx<=0;tx<=status;count<=0;overflow<=0; end
            else if(release_edge) begin
                if(count==32 && !overflow && crc24(rx[31:8])==rx[7:0]) begin
                    valid<=1;command<=rx[31:24];address<=rx[23:16];data<=rx[15:8];
                end else packet_error<=1;
            end else if(!cs_sync[1]) begin
                if(rise) begin
                    if(count<32) begin rx<={rx[30:0],mosi_sync[1]};count<=count+1'b1; end
                    else overflow<=1;
                end
                if(fall) tx<={tx[30:0],1'b0};
            end
        end
    end
endmodule
`default_nettype wire

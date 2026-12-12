; Single-byte SPI controller transfer, mode 0, MSB first.
; GPIO0=MOSI, GPIO1=SCK, GPIO2=MISO, GPIO3=CS_n. Transmit 0xA6, return RX in R1.
SET 0x08
DIR 0x0B
WAIT 7
SET 0
MOVI R0, 0xA6
MOVI R3, 8
bit:
MOV R2, R0
ANDI R2, 0x80
JNZ R2, send_one
JMP data_ready
send_one:
MOVI R2, 1
data_ready:
OUT R2
WAIT 7
ADDI R2, 2
OUT R2
WAIT 7
SHL R1
READ R2
ANDI R2, 4
JNZ R2, receive_one
JMP clock_low
receive_one:
ADDI R1, 1
clock_low:
SET 0
SHL R0
ADDI R3, 0xFF
JNZ R3, bit
WAIT 7
SET 0x08
WAIT 7
HALT

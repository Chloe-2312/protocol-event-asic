; FoRG ISA v0.1, logical SCL=bit7, SDA=bit0; wrapper enforces open drain.
; Probe address 0x50 write (0xA0). Shift-right data uses bit-reversed 0x05.
; Fill with ones so the ninth SDA bit is released for the slave ACK.
; SCL poll loops are guarded by the channel's wall-clock operation watchdog.
SET 0x80
DIR 0x81
WAIT 249
MOVI R0, 0x05
MOVI R1, 9
bit:
SET 0
MOV R2, R0
ANDI R2, 1
OUT R2
WAIT 249
ADDI R2, 0x80
OUT R2
scl_wait:
READ R3
ANDI R3, 0x80
JNZ R3, high
JMP scl_wait
high:
WAIT 249
READ R3
SHR R0
ADDI R0, 0x80
ADDI R1, 0xFF
JNZ R1, bit
SET 0
WAIT 249
SET 0x80
stop_wait:
READ R2
ANDI R2, 0x80
JNZ R2, stop_high
JMP stop_wait
stop_high:
WAIT 249
SET 0x81
HALT

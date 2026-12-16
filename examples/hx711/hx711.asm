; HX711 digital read at 20 MHz. UIO0 = DOUT, UIO4 = PD_SCK.
; On COMPLETE the raw two's complement sample is in R0:R1:R2, MSB first.
; Start clears all four registers. Keep PD_SCK low while DOUT is high.
SET 0
DIR 0x10
ready:
READ R3
ANDI R3, 1
JNZ R3, ready

; R2 counts each of the first two octets. Both bit paths take equal time.
MOVI R2, 8
high:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R0
ANDI R3, 1
JNZ R3, high_one
JMP high_done
high_one:
ADDI R0, 1
high_done:
ADDI R2, 0xff
JNZ R2, high

MOVI R2, 8
middle:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R1
ANDI R3, 1
JNZ R3, middle_one
JMP middle_done
middle_one:
ADDI R1, 1
middle_done:
ADDI R2, 0xff
JNZ R2, middle

; R2 now holds zero. Unroll the last octet to reuse it for the data.
low7:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R2
ANDI R3, 1
JNZ R3, low7_one
JMP low7_done
low7_one:
ADDI R2, 1
low7_done:
low6:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R2
ANDI R3, 1
JNZ R3, low6_one
JMP low6_done
low6_one:
ADDI R2, 1
low6_done:
low5:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R2
ANDI R3, 1
JNZ R3, low5_one
JMP low5_done
low5_one:
ADDI R2, 1
low5_done:
low4:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R2
ANDI R3, 1
JNZ R3, low4_one
JMP low4_done
low4_one:
ADDI R2, 1
low4_done:
low3:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R2
ANDI R3, 1
JNZ R3, low3_one
JMP low3_done
low3_one:
ADDI R2, 1
low3_done:
low2:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R2
ANDI R3, 1
JNZ R3, low2_one
JMP low2_done
low2_one:
ADDI R2, 1
low2_done:
low1:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R2
ANDI R3, 1
JNZ R3, low1_one
JMP low1_done
low1_one:
ADDI R2, 1
low1_done:
low0:
SET 0x10
WAIT 6
READ R3
SET 0
SHL R2
ANDI R3, 1
JNZ R3, low0_one
JMP low0_done
low0_one:
ADDI R2, 1
low0_done:

; Extra clock count selects the NEXT conversion. 1 = A128, 2 = B32, 3 = A64.
MOVI R3, 1
select:
SET 0x10
WAIT 8
SET 0
WAIT 5
ADDI R3, 0xff
JNZ R3, select
HALT

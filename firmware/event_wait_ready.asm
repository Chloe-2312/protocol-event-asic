; Drive a request on GPIO1 and wait for the peer's READY on GPIO0.
DIR 0x02
SET 0x02
poll:
READ R0
ANDI R0, 1
JNZ R0, done
JMP poll
done:
HALT

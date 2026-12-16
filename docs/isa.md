# Programming the protocol engine

The same eight UIO pins can run separate UART transmit and receive programs,
read or write I²C registers, or exchange SPI bytes in modes 0–3. See the
[parameterised examples](../examples/protocols/README.md) for the 20 MHz
settings and limits. The host SPI port and
two scheduled pulse outputs use separate pins. The four task slots are
independent of the program store.

The [HX711 weighing example](../examples/hx711/README.md) was added after
the layout was frozen. It uses this same instruction set and host interface.

## Load a program

From the repository root, assemble the request/ready example and generate
the corresponding host SPI frames.

```sh
python3 scripts/forg_firmware.py firmware/event_wait_ready.asm
python3 scripts/event_host.py program firmware/event_wait_ready.asm
```

The first command prints instruction words as decimal integers. The second
prints four-byte frames in hex. Send them using the [host SPI interface](event-control.md#host-spi).
Check the replies, select push-pull mode (0x17, address 0, data 0), and
start at word zero (0x14, address 0, data 0). Each reply arrives in the next
frame. Read status with 0x16 followed by a NOP.

The program asserts a request on UIO1 and polls UIO0. When it sees READY
high it halts, releasing the pins. If READY stays low, the independent
timeout releases them after the execution budget runs out. The default
20,000 clocks correspond to 1 ms at 20 MHz. A zero budget prevents start.
The scheduler continues to check its own position windows in either case.

## Instruction format

The 512-byte program SRAM holds up to 256 words. Each 16-bit word contains
an opcode [15:12], destination register [11:10], source register [9:8]
and immediate [7:0]. Unused fields are ignored. Registers R0–R3 are eight
bits wide. The assembler accepts decimal or hexadecimal integers, labels
on their own lines and comments beginning with a semicolon.

| Hex | Instruction | Effect |
| --- | --- | --- |
| 0 | SET n | Write the output data byte |
| 1 | WAIT n | Delay the next instruction by n additional clocks |
| 2 | JMP a | Jump to absolute word address a |
| 3 | READ Rd | Sample the synchronised input byte |
| 4 | MOVI Rd, n | Load n |
| 5 | MOV Rd, Rs | Copy Rs to Rd |
| 6 | JNZ Rd, a | Jump to a if Rd is nonzero |
| 7 | SHR Rd | Shift right one bit, inserting zero |
| 8 | SHL Rd | Shift left one bit, inserting zero |
| 9 | OUT Rd | Write Rd to the output data byte |
| A | DIR n | Set direction bits, 1 for output and 0 for input |
| B | ANDI Rd, n | Replace Rd with Rd AND n |
| C | ADDI Rd, n | Add n to Rd modulo 256 |
| D | HALT | Complete and release the pins |
| E | FAULT | Report a fault and release the pins |
| F | NOP | Advance without changing data |

Start fetches the entry word and clears the four registers, direction and
output data. Instructions normally take one clock each. WAIT n takes n+1
clocks including issue. A branch uses all eight address bits. Fetching
outside the committed image faults, including falling through word 255.
The last budgeted clock can still execute HALT or report a fault. A
timeout otherwise stops execution. Reset or deselection requires reloading.

For open-drain pins, writing high releases the driver. Supply external
pull-ups and allow for the two input synchroniser stages before sampling.
See the [wiring examples](../firmware/README.md) and
[engine RTL](../src/event_protocol_engine.v).

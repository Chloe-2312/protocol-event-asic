# UART receive, SPI modes 0–3 and I²C register access

The [four-engine regression](../../docs/verification-status.md#four-engine-submission-candidate)
also verified this example on `90c2abc` RTL and routed gates. The original
single-engine experiment is documented below.

An inspection machine can use the same eight programmable pins for a UART
status byte, an SPI peripheral or an I²C register device. The host chooses
one program at a time. The two position-triggered outputs use separate
hardware. The examples run on the 20 MHz netlist from
[3551ad5](https://github.com/Chloe-2312/protocol-event-asic/tree/3551ad5).
Only the programs change. None of the examples uses a new instruction.

## Generate, assemble and load

Run these commands from the repository root. The generator writes plain
[assembly](../../docs/isa.md), so users can inspect or modify the program
before loading it. The last two commands show how to assemble one example
and generate the host SPI frames. They do not communicate with a board.

```sh
python3 examples/protocols/programs.py uart-rx --baud 115200 > uart.asm
python3 examples/protocols/programs.py spi --mode 3 --tx 0x7e > spi.asm
python3 examples/protocols/programs.py i2c --khz 400 --address 0x2d --register 0xa3 --read 2 > read.asm
python3 examples/protocols/programs.py i2c --khz 100 --address 0x50 --register 0x12 --write 0x96 0x69 > write.asm
python3 scripts/forg_firmware.py read.asm
python3 scripts/event_host.py program read.asm
```

Use the [host SPI interface](../../docs/event-control.md#host-spi) to upload
the frames while the engine is idle. Check each response, including the
commit response in the next frame. Configure the pin mask with command
`0x17` at address zero. Set a nonzero execution budget using the four
little-endian bytes of `0x15`. Start with `0x14` at word zero. Read `0x16`
at the register index. Bits 26–24 give the status. Only take the low data
byte on status 2 (complete). Status 3 signals a program fault and 4 a timeout.
The host must retrieve the result before restarting. Each start clears R0–R3.

| Program | Wiring and direction on the chip | Open-drain mask | Result | Words / 256 |
| --- | --- | --- | --- | ---: |
| UART RX | UIO0 in, idle high | 0x00 | R1 | 28–48 |
| SPI controller | UIO0 MOSI out, UIO1 SCK out, UIO2 MISO in, UIO3 active-low CS out | 0x00 | R1 | 32–34 |
| I²C controller | UIO7 SCL, UIO0 SDA, both with external pull-ups | 0x81 | R0 first byte, R2 second if requested | 125–199 |

The SPI clock of the **host port** always uses mode 0. Changing the mode
above changes the **peripheral** clock generated on UIO1. Keep peripheral
CS high with a pull-up while the program releases its pins. Use compatible
logic levels and the external interface required by the actual device.

## What the pin tests check

The [independent peers](test_protocols.py) use external signals only.
All program uploads, status reads and result reads go through host SPI.
The counts below are scenarios inside three tests. Expected errors count
as a pass only if the correct error occurs and the pins are released.

* **UART, 10 scenarios.** The source sends an idle-high 8N1 frame, LSB
  first. The receiver confirms a candidate start bit at its midpoint and
  samples near each bit centre. The tests include 9,600, 57,600 and 115,200
  baud, short false starts, selected ±2% rate offsets at 115,200, a bad
  stop bit and no start. Eight bytes matched, one framing error returned
  FAULT and one silent source timed out. The 9,600 baud test sets a
  24,000-clock budget because one frame takes about 20,833 clocks, longer
  than the default 20,000. The other tests use 5,000 clocks.
  [UART trace](../../docs/evidence/3551ad5/uart-trace.json)
* **SPI, 16 exchanges.** Four different replies per mode
  exercise both bit polarities. The target checks the transmitted byte,
  idle clock level, active chip select, data stability at the sample edge
  and 16 clock transitions, each separated by 20 cycles (500 kHz SCK).
  Modes 0 and 2 sample on the leading edge, modes 1 and 3 on the trailing
  edge. All 16 received bytes matched. The budget was 1,000 clocks.
  [SPI trace](../../docs/evidence/3551ad5/spi-trace.json)
* **I²C, 19 transactions.** The controller sends a seven-bit address with
  the write bit and an eight-bit register index. It either writes one or
  two bytes or issues a repeated START, addresses the target for reading,
  reads one or two bytes, NACKs the last byte and sends STOP. The model
  checks ownership of SDA, each bit and ACK, START/STOP ordering, clock
  widths and setup intervals. At 20 MHz the nominal low/high times are
  100/100 clocks at 100 kHz and 30/20 clocks at 400 kHz. A 37-clock stretch
  adds 40 clocks in total because the program polls SCL every four clocks.
  Thirteen transfers succeeded. Five target NACKs caused STOP and FAULT.
  A stuck SCL produced a timeout after 11,000 clocks and pin release. The
  next read succeeded after the peer released the bus. The trace uses
  `stretch_clocks = -1` for a permanently held clock during that test.
  [I²C trace](../../docs/evidence/3551ad5/i2c-trace.json)

The existing [UART transmitter](../../firmware/event_uart_tx.asm) is a
separate image. The receive example handles a single byte per start.
Continuous barcode strings would need buffering, framing and an interface
to the host. SPI and I²C exercise the controller role. These tests do not
demonstrate an SPI or I²C target, multi-controller arbitration, automatic
bus recovery, analogue rise times or communication with physical devices.

[Repeat the tests](../../docs/reproducing-verification.md) using the archived
netlist. Protocol references include [Microchip UART framing](https://onlinedocs.microchip.com/oxy/GUID-EC8D3BAB-0B5E-454F-AB6E-6A7C91C6F103-en-US-3/GUID-585072A2-2328-4EDD-B24F-E2E7672632B5.html),
[Microchip SPI modes](https://onlinedocs.microchip.com/oxy/GUID-80B1922D-872B-40C8-A8A5-0CBE009FD908-en-US-3/GUID-FE267563-79CA-426B-AEE6-6D520EFE3C4E.html)
and [NXP UM10204, sections 3 and 6, table 11](https://www.nxp.com/docs/en/user-guide/UM10204.pdf#page=44).

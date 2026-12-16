# Protocol-engine example programs

Use the [ASIC instruction set](../docs/isa.md) and the
[SPI loading sequence](../docs/event-control.md#host-spi).
The [upstream FoRG notes](../third_party/forg/isa-v0.1.md) describe an
earlier 32-word engine with different loading and pin conventions.

- i2c_probe.asm / hex: an address-0x50 write probe, ACK and STOP.
  Connect SCL to UIO7 and SDA to UIO0 with pull-ups. Before starting, set
  the open-drain mask to 0x81 with command 0x17, address zero.
  Nine iterations send the reversed address bits and release SDA for ACK.
- event_wait_ready.asm: waits for a ready input before returning a result.
- event_uart_tx.asm: small UART transmit example used by the event-control
  reload test.
- event_spi_mode0.asm: one full-duplex 8-bit SPI controller transfer (mode 0,
  MSB first). GPIO0 is MOSI, GPIO1 SCK, GPIO2 MISO, and GPIO3 CS_n. The program
  transmits `0xA6` and stores the received byte in `R1`. Disable open drain
  (command `0x17`, data `0x00`), then start at address zero (`0x14`). Read
  `R1` with protocol status command `0x16`, address `1`. An external pull-up
  on CS_n keeps the target deselected when the engine releases its pins.

Edit assembly and load the resulting image through the event-control host
interface. `scripts/forg_firmware.py` provides the shared assembler used by the
local and Manhattan Reasoning tests; `scripts/event_host.py` creates SPI frames.

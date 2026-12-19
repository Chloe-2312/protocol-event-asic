# Programmable ASIC with independent event control

The host uploads programs for up to four protocol engines and schedules
position-triggered pulses. The chip tracks encoder movement, captures entry
events and controls two timed outputs. See [the host interface](event-control.md) and
[the engine, data memory and recorder commands](multi-engine.md).

| Pin | Function |
| --- | --- |
| UI0 | Digital part-present input, rising-edge capture |
| UI1 | Forward encoder step, rising edge adds one count |
| UI2 | Host SPI CS_n, idle high |
| UI3 | Host SPI SCK, idle low |
| UI4 | Host SPI MOSI |
| UI5 | Optional active-high action-ready input |
| UO0 | Camera trigger pulse |
| UO1 | Reject trigger pulse |
| UO2 | Host SPI MISO, drives low between frames |
| UO3 | Protocol engine 0 busy |
| UO4 | Entry capture pending |
| UO5 | Protocol engine 1 busy |
| UO6 | Protocol engine 2 busy |
| UO7 | Protocol engine 3 busy |
| UIO0–7 | Programmable peripheral GPIO, shared by the four engines |

Use a continuous clock and a clocked active-low reset. The design target is
20 MHz. Hold the part and encoder inputs high and low for at least three
chip clocks each. Protocol GPIO inputs pass through two synchronizer flops.
Firmware timing must allow for that input latency. The timed outputs are
logic-level signals for external device controllers.

After reset, engine 0 owns all eight peripheral pins. The host can give pins to
the other engines. Every engine reads all pins, but only the owner drives one.

After reset or deselection, upload and commit a program before starting the
protocol engine. The position counter starts at zero and pending tasks clear.

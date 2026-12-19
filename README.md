# A Programmable ASIC with Independent Event Control

A small programmable I/O chip for inspection equipment. The host submits
position-triggered actions, such as firing a camera or a reject mechanism.
Dedicated hardware tracks those actions and generates pulses while the
programmable protocol engine communicates with a peripheral.

The active design has four programmable protocol engines, each with 256 16-bit
program words and 512 bytes of data storage. They share eight GPIO pins.
The independent event controller provides four operation slots with parallel position checks and per-output
priority selection, four-round bounded replay, and two independently timed outputs. The host loads protocol programs and submits
actions through a separate SPI port. The default Tiny Tapeout configuration
targets IHP CMOS5L, 8 × 4 tiles, a 20 MHz clock, and the chain/replay features
enabled in the top-level defaults.

## What can a new program change?

The routed chip can receive a UART byte at three baud rates, exchange an
SPI byte in each of modes 0–3 and read or write I²C registers at 100 or
400 kHz. A host can change the rate, SPI mode, register address or payload
by generating and loading a new program. The original UART transmitter,
SPI example and I²C probe remain available. See the [program generator,
pin assignments and 45 test cases](examples/protocols/README.md).
Each engine runs one program at a time. The fixed host SPI port is separate.

## Can the same chip read a new sensor?

After layout we added a [weighing station example](examples/hx711/README.md).
The host replaces the UART program with a 109-word HX711 reader over SPI,
without resetting the chip. The new program reads 24-bit samples and selects
the next conversion by pulse count. Even when the scale never signalled
ready, a scheduled camera pulse began two clocks after the target encoder
edge in simulation. The RTL and the frozen routed netlist produced identical
[HX711 traces](docs/evidence/3551ad5/hx711-trace.json).

[Reproduce the 17 tests](docs/reproducing-verification.md) or run just
the new example with `python3 scripts/verify_release.py rtl --suite hx711`.

## Can the chip also emulate a device?

The [One chip, two roles examples](examples/two_roles/README.md) follow two
cartons on a variable-speed conveyor, then use new programs to emulate a
UART code reader, an HX711 scale, and SPI and I²C targets. Run the seven additional simulations
with `python3 scripts/verify_release.py rtl --suite two-roles`.

## Four-engine verification

Compared with 3551ad5, this version adds three protocol engines, data memory,
mailboxes between engines and a pin recorder. The event scheduler is unchanged. The measurements
elsewhere in this README belong to hardware 3551ad5. See [the design, results
and open steps](docs/multi-engine.md).

## Run the first acceptance test

```bash
bash scripts/test-local.sh
```

The pin-level tests cover a camera pulse at encoder position 4200 during a
stalled I²C address probe and concurrent host traffic, simultaneous output
pulses, task conflicts, entry capture, a full 512-byte program upload, UART TX,
and a bidirectional SPI mode-0 byte transfer through the programmable GPIO.
Simulation waveforms and results are written to `test/tb.fst` and
`test/results.xml`.

Generate SPI frames for the example without having to write them by hand:

```bash
python3 scripts/event_host.py program firmware/event_wait_ready.asm
python3 scripts/event_host.py task 0 161 4200 4204 200 0
```

The second command stages task 161 in slot 0. Its earliest and latest start
positions are 4200 and 4204, its pulse width is 200 clocks, and it drives
output 0. At the target clock this produces a 10 µs pulse.

- [Architecture, host commands, and acceptance limits](docs/event-control.md)
- [Instruction set, timing and program loading](docs/isa.md)
- [Protocol examples and wiring](firmware/README.md)
- [Verification results and official flow](docs/verification-status.md)
- [Submission checklist](docs/submission-checklist.md)
- [Lookahead, linked actions and replay](docs/lookahead-and-chains.md)
- [Matched ASIC and PIO timing comparison](docs/timing-comparison.md)
- [Scheduling and task admission experiments](docs/scheduler-experiments.md)
- [Design iteration log and timing optimization history](docs/design-iteration-log.md)
- [Manhattan Reasoning FPGA fixture](docs/event-control.md#fpga-acceptance)
- [Tiny Tapeout pinout](docs/info.md)
- [FoRG source attribution](third_party/forg/README.md)

In the original I²C test, the camera pulse began two clocks after the
target encoder edge in both the normal and stalled runs and lasted 200
clocks. See the [verification record for hardware 3551ad5](docs/verification-status.md)
for the test conditions and limits.

The ASIC uses a 512-byte single-port IHP SRAM for protocol programs. The
portable FPGA top uses inferred memory with the same read and write behavior.
See [ASIC physical implementation](docs/event-control.md#asic-physical-implementation)
for the SRAM configuration and physical checks.

The [official GDS workflow](https://github.com/Chloe-2312/protocol-event-asic/actions/workflows/gds.yaml)
publishes the layout, Tiny Tapeout precheck and gate-level regression for the
public submission.

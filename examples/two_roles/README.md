# One chip, two roles

Load a program to receive IDs on an inspection line. Load a different program
to emulate the reader, a scale, or an SPI or I²C target on a test bench. All
seven examples first ran on `3551ad5` at 20 MHz. The [four-engine
regression](../../docs/verification-status.md#four-engine-submission-candidate)
reproduced all seven traces on the `90c2abc` RTL and routed gates.

| Demo | What to look for | Reference trace |
| --- | --- | --- |
| [line](test_line.py) | The simulated belt changes speed twice. The host reads A07 and B12, schedules both camera pulses and selects only A07 for rejection. The chip issues pulses at encoder counts 250, 500 and 550, each two clocks after the corresponding edge. | [Positions and output edges](evidence/line-trace.json) |
| [bench](test_bench.py) | [Two instances](tb_pair.v) run different programs. The test forwards the reader's UIO1 to the receiver's UIO0. It checks a valid ID, a wrong but well-formed ID, a framing error, a late reply, silence and a final valid ID. Each camera pulse starts two clocks after its target edge and lasts 200 clocks. | [Six exchanges](evidence/bench-trace.json) |
| [scale](test_scale.py) | The chip emulates the digital side of an HX711. A separate controller model clocks it at 250 kHz and checks a nominal sample, both signed limits, a delay and silence. | [Five responses](evidence/scale-trace.json) |
| [SPI target](test_spi_target.py) | Two instances wired pin to pin. The [existing controller program](../protocols/README.md) exchanges a byte with the [target program](bus_targets.py) in modes 0–3 at 500 kHz. A separate controller model repeats it with five values at 250, 500 and 625 kHz. Deselecting the target after three bits gives FAULT, and an undriven MISO reads 0xFF. | [21 checks](evidence/spi_target-trace.json) |
| [I²C target](test_i2c_target.py) | The same arrangement for one register at address 0x50. One- and two-byte reads and writes pass at 100 kHz, and at 400 kHz with clock stretching. The target ignores another address, refuses an unknown register and can hold SCL low until the controller times out. A bus monitor decodes every transfer from SCL and SDA alone. | [19 transfers](evidence/i2c_target-trace.json) |
| [Fast SPI target](test_spi_fast.py) | Two bytes per selection against a controller model, with 12 starting phases per speed. All four modes pass at 500 kHz and 1 MHz. At 1.11 MHz four of 12 transfers fail in mode 1. | [12 speed checks](evidence/spi_fast-trace.json) |
| [Serving I²C target](test_i2c_serve.py) | One program start answers eight transfers from a second chip and a controller model in turn, at 100 and 400 kHz. It stays available after another address and after an unknown register. The host reads the written bytes while the program runs. | [16 transfers](evidence/i2c_serve-trace.json) |

## Reproduce

Follow the [simulator setup](../../docs/reproducing-verification.md). The focused gate commands below use the earlier single-engine netlist.
Run these commands from the repository root. Omit `--fetch-models` if the
pinned standard cell models are already present.

```sh
python3 scripts/verify_release.py rtl --suite two-roles
python3 scripts/verify_release.py gates --suite two-roles --fetch-models
```

Use `--suite line`, `bench`, `scale`, `spi_target`, `i2c_target`,
`spi_fast` or `i2c_serve` for a single demo. The four target suites each take 25 to 35 minutes on the routed netlist.
The runner checks the test result and compares the generated JSON byte for
byte with the archived trace before copying it and `results.xml` to
`output/release-checks/<mode>-<demo>/`. Check the command exit status before
using saved results. These demos run separately from the 17 release tests.

## What is programmable?

[role_programs.py](role_programs.py) generates assembly. The ID receiver uses
198 of 256 instruction words. A reader sending A07 uses 69 words and a scale
returning a normal sample uses 64. Each engine executes one program at a time.
To inspect the receiver and print its SPI upload frames, run the following.

```sh
mkdir -p output/two-roles
python3 -c 'from examples.two_roles.role_programs import id_receiver; print("\n".join(id_receiver()))' > output/two-roles/receiver.asm
python3 scripts/event_host.py program output/two-roles/receiver.asm
```

The SPI target uses 168 to 176 words and the I²C target 125, or 134 with clock
stretching. `spi_target` reports an aborted byte and is meant for 500 kHz.
`spi_target_fast` takes 234 to 239 words, reaches 1 MHz and gives up that check.
`i2c_target(..., serve=True)` has the same size and returns to idle after each
STOP until the run limit, so its final status is TIMEOUT by design. Each SPI
start still serves one selection. These examples use registers for payload storage. The [multi-engine programs](../multi_engine/README.md) use data SRAM to serve 256-byte memories.
For I²C, set the open-drain mask 0x81 and supply pull-ups.

The receiver handles one three-byte 8N1 ID per start at 174 clocks per bit
(nominally 115,200 baud). The host decides whether a valid ID such as Z99 is
expected. A late or absent reader response reaches the 20,000-clock timeout.
The scale trace labels 0x7FFFFF “out of range”. It is the largest positive
signed 24-bit value. Any acceptable weight range is an application decision.

The experiments check digital pins and status. They do not measure actual
camera exposure, pusher motion, analog weighing accuracy or board delays.

## Source

The line, bench and scale tests, two-instance testbench and `role_programs.py` come from
`research-proposal/one-chip-two-roles/two-roles-demo.zip` (SHA-256
`671066f088a6499176e0db21ed78fe327d08ebbc5157f513896e74a71edc40f8`).
The original RTL and gate traces were identical, so this directory keeps
one reference per experiment. The repository runner replaces the archive's
machine-specific launch script.

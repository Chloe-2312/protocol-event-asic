# Event control and host interface

The host assigns product identities and makes inspection decisions. The
chip counts forward encoder steps, captures the count at part arrival, and
tracks four host-submitted operations. A task carries an ID, an earliest
position, an inclusive latest position, a pulse length, and an output number.
A task can additionally require the action-ready input to be high.

The scheduler checks all four task records in parallel. Each record computes
its earliest and latest position tests at the same time. Policy 6 prioritises
the earliest closing window on each output, then shorter pulses and slot
order. Set a nonzero nominal step interval with 0x25 to enable one-step
[lookahead](lookahead-and-chains.md#what-the-circuit-does). Both output
counters run independently. A launch consumes the slot until the pulse ends,
and the result occupies the slot until the host releases it.
An eligible task can wait for its output to become free. If the position
window closes after that task was blocked by an active output, the result is
a conflict. Otherwise a missed position window returns expired. Cancelling an
accepted task or waiting on a wall-clock deadline for motion is outside this
prototype. A stopped encoder holds the current position.

The position counter and position differences wrap at 32 bits. Submit
position windows less than half the counter range and service tasks within
that range. The part input has one capture entry. If an arrival comes before
the host acknowledges the prior capture, the chip preserves the prior
position and sets the overrun flag.

Each of the [four protocol engines](multi-engine.md) uses the FoRG instruction encoding with 8-bit branch
targets. The host loads one to 256 words into a synchronous program store,
commits the complete image, and starts execution at a selected entry point.
The committed word count bounds fetches. A countdown limits each started
operation. Completion or an instruction fault wins on the last allowed
execution edge. The engine releases its GPIO outputs on completion, fault,
or timeout. The scheduler, encoder, and pulse counters have their own state
and continue to run during a protocol wait.

Each protocol pin defaults to push-pull. The idle host can configure an
open-drain mask for I²C. Logical highs on those pins release the output
driver. External pull-ups supply the high level on a board.

## Programmable device interfaces

The [UART RX, SPI and I²C programs](../examples/protocols/README.md)
use the same 512-byte store as the original programs and the
[HX711 example](../examples/hx711/README.md). The host reads received
bytes through command 0x16 and associates them with a product. These controller examples handle one transaction per start. The
[streaming programs](../examples/multi_engine/README.md) can handle multiple transfers. A pulse result records the
electrical command only. Physical action needs separate feedback.

## Host SPI

The reused physical transport is SPI mode 0, MSB first. Each CS frame carries
four bytes: command, address, data, CRC-8. The polynomial is 0x07 with zero
initial value. The first response byte is shifted out MSB first. Each frame
returns the response to the preceding frame. Send a valid NOP after a request
when a separate transaction is needed to retrieve the response. Keep each SCK
half-period and the gap around CS at least four chip clocks. At the 20 MHz
design target, host SCK is at most 2.5 MHz.

| Command | Address and data | Result |
| --- | --- | --- |
| 0x00 NOP | Both zero | Success |
| 0x10 Begin upload | Both zero | Clear program validity and start at word zero. Allowed while the engine is idle. |
| 0x11 Stage low byte | Word index, byte | Stage the low byte of the next sequential word. |
| 0x12 Write high byte | Same word index, byte | Write both bytes and advance the upload address. |
| 0x13 Commit program | Both zero | Enable execution from the loaded image. |
| 0x14 Start program | Entry address, data zero | Start when the program is valid and the engine is idle. |
| 0x15 Set execution timeout | Byte index 0 to 3, byte | Update the little-endian clock budget while the engine is idle. Default 20,000 clocks. |
| 0x16 Read protocol state | Register index 0 to 3, data zero | Status in bits 26:24, upload and validity in bits 27 and 28, word count in bits 16:8, selected register in bits 7:0. |
| 0x17 Set open-drain mask | Address zero, GPIO mask | Configure output mode while the engine is idle. The address probe uses mask 0x81 with SCL on GPIO7 and SDA on GPIO0. |
| 0x20 Stage task byte | Byte index 0 to 14, byte | Write one byte of the staging record. |
| 0x21 Submit task | Slot 0 to 3, data zero | Accept a complete record into a free slot. Retain staging if the submission is rejected. |
| 0x22 Read task | Slot 0 to 3, data zero | State in bits 18:16 and task ID in bits 15:0. |
| 0x23 Release result | Slot 0 to 3, data zero | Release a slot after completion, expiry, or conflict. |
| 0x24 Read launch position | Slot 0 to 3, data zero | 32-bit measured launch position, zero until launch. |
| 0x30 Read arrival position | Both zero | Captured position when pending. |
| 0x31 Read arrival state | Both zero | Overrun bit 17, pending bit 16, and sequence bits 15:0. |
| 0x32 Acknowledge arrival | Both zero | Clear capture pending and overrun. |
| 0x33 Read position | Both zero | Current 32-bit position. |

The 15 staged task bytes are little-endian: ID (2), earliest position (4),
latest position (4), pulse clocks (4), and flags (1). Flag bit 0 selects the
output. Flag bit 1 requires the readiness input. For linked tasks, bit 4
enables the link, bits 3:2 select a previously submitted parent slot, and
bit 5 selects its failure branch. Use zero for unused bits. Commands 0x40–0x46
stage two consecutive bytes per frame (address field first), then 0x47
stages the flags in the address field with data zero. Submit with 0x21.
See [chain and replay commands](lookahead-and-chains.md#spi-commands-and-reproduction)
for 0x25–0x2A.
State values are 0 free, 1 pending, 2 running, 3 complete, 4 expired, 5 waiting
for a busy output, 6 conflict, and 7 skipped. Protocol states are 0 idle, 1 executing,
2 complete, 3 fault, and 4 timeout. Commands that do not return a register
value return 0xA5000000 plus a code: 0 success, 1 packet error, 2 unknown
command, 3 invalid argument, 4 engine busy, 5 upload sequence error,
6 slot occupied, or 7 incomplete task.

## First acceptance workload

Load the I²C address-probe firmware and schedule a 200-cycle camera pulse in
the position window 4200–4204. Repeat the same encoder and host inputs with the
auxiliary device responding normally and with its clock held low across the
camera trigger. The camera output must rise once within 40 clocks of the target encoder edge,
hold for 200 clocks, and report completion. The stalled program must
eventually report a timeout and release its pins. The test compares the
trigger delay under identical host traffic and encoder stimulus.

These test parameters are a prototype workload at the 20 MHz target. The
same pin-level testbench exercises the RTL and the routed gate-level netlist.
Comparison with an optimised RP2350 implementation is a separate measurement.

## Local results

This section describes the earlier v0.2 implementation. For the four-round
candidate, see the [verification record](verification-status.md).

All six pin-level Icarus/cocotb test cases passed. The normal I²C probe transmitted
address byte 0xA0 and received an ACK from the modelled device. When the
device held SCL low, the camera still started two clocks after the same
encoder edge, matching the normal run. Both pulses lasted 200 clocks. The
stalled engine subsequently reported timeout. Separate tests verified two
overlapping outputs, occupied-slot rejection and release, position capture,
loading all 256 instruction words, 8N1 UART transmission, and bidirectional
SPI mode-0 transfer on the same engine. The stress test placed the encoder
edge inside an active host SPI status frame while the device held SCL low.

Yosys maps the FPGA program store to one block RAM. Direct IHP-cell synthesis
of the current RTL reports 0.112 mm² of standard cells excluding the SRAM
macro. The final routed v0.2 checkpoint contains 0.187 mm² of standard cells
and a 0.028 mm² SRAM macro before filler cells.

## FPGA acceptance

`event_mrg` connects the same core to a Wishbone port. A fixture on the FPGA
generates encoder pulses, drives a modelled I²C target, and records pulse
edges in clock cycles. The host configures the workload and reads results over
Wishbone. It does not supply cycle-by-cycle inputs over the network.

```bash
bash scripts/test-local.sh TARGET=mrg
```

With the Manhattan Reasoning SDK installed and an allowlisted account signed in
with `mrg login`, run the same checks on a cloud FPGA:

```bash
python scripts/event_mrg.py
```

The fixture pauses at encoder count 4199 to start the probe, then advances
through the trigger window after 7000 chip clocks. The fixed-speed run uses 16
clocks per encoder step, and the changing-speed run switches from 24 to 8.
Each profile is replayed with a responding I²C target and with SCL held low.
The aligned replay controls for when the host's start command arrives, while
the parallel scheduler checks all records on every clock.
The client checks for exactly one camera pulse at counts 4200–4204, a delay
of at most 40 clocks from the target edge, a width of exactly 200 clocks,
and zero reject pulses. It also checks the task result and requires the
stalled probe to time out and release its GPIO outputs. The simulation
cross-checks the fixture's counters against independent signal observations.

In the v0.2 RTL simulation with aligned replays, all four runs triggered at
count 4200 with the parallel scheduler's two-clock decision latency and a
200-clock pulse width. The test delays one host start command to exercise the
alignment. Yosys mapped the program store to one ECP5 block RAM. The earlier
serial-scan fixture measured seven clocks end-to-end because it included the
separate fixture phase; that historical number is not used as the v0.2 ASIC
timing result.

### Cloud FPGA result

The current Manhattan Reasoning cloud build ran the fixture at 20 MHz on an
ECP5. The encoder and I²C target were modelled on the same FPGA. Each run
produced one camera pulse and zero reject pulses.

| Encoder profile | I²C response | Trigger position | Delay | Pulse width |
| --- | --- | ---: | ---: | ---: |
| Fixed speed | ACK | 4200 | 2 clocks | 200 clocks |
| Fixed speed | SCL held low | 4200 | 2 clocks | 200 clocks |
| Variable speed | ACK | 4200 | 2 clocks | 200 clocks |
| Variable speed | SCL held low | 4200 | 2 clocks | 200 clocks |

Both stalled probes timed out and released the engine's GPIO outputs. The
fixture uses aligned start phases when comparing the two I²C conditions. This
is independent FPGA evidence, not ASIC physical signoff.

The register map uses byte offsets in the host API:

| Offset | Register | Meaning |
| --- | --- | --- |
| `0x00` | Command | Write the existing opcode, address, and data in bits 23:0. |
| `0x04` | Response | Read the command result. |
| `0x08` | Control | Bit 0 starts a run, bits 1 and 2 select an I²C stall and variable speed, and bit 3 resets the fixture and core. |
| `0x0C` | Status | Bits 0–6 indicate running, done, protocol busy, protocol busy at trigger, protocol output enabled, ACK seen, and SCL held low. |
| `0x10`–`0x20` | Pulse measurements | Camera pulse count, launch position, delay, width, and reject pulse count, in that order. |

## ASIC physical implementation

See the [four-engine layout](multi-engine.md#routed-layout) for revision `90c2abc`.
Each engine in the Tiny Tapeout top uses `RM_IHPSG13_1P_256x16_c2_bm_bist` for its program
store. It accepts writes while the protocol engine is idle and fetches the next
word on the edge that retires the current instruction. The FPGA version keeps
the same interface and uses inferred block RAM. After reset, the host must
load and commit a program before starting the engine.

The SRAM declaration, PDN Tcl, and LibreLane plugin come from the
[Tiny Tapeout SRAM example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example/tree/15ac9bc8560384d1ca7b24e5df0b7b82357d98db).
The vendored simulation models retain their IHP notices. The local stripe
step splits VPWR tracks where the macro LEF separates the peripheral and array
power shapes. The segments connect through standard-cell rails above and below
the macro. Only continuous stripes are exported as top-level power pins.
LibreLane checks power again after routing, when these connections are present.
The Tiny Tapeout precheck runs its KLayout rule deck on the finished GDS.

### Historical v0.2 build

The local build targets the Tiny Tapeout `ttihp27a` 8 × 4 IHP CMOS5L tile and
uses LibreLane 3.1.0.dev8 with a 50 ns clock and PDK revision
`e73adb4045731ddec21634146d536380057f6a26`. Its GDS, LEF, routed netlist, and
verification reports are saved locally in `output/optimization-v1`. The reports
include post-route timing, power connectivity, LVS, and gate-level results.
See [verification status](verification-status.md) for the GitHub Actions
results and their scope.

The v0.2 routed standard cells and SRAM occupy 0.215 mm² excluding filler
cells. The full 8 × 4 tile boundary is about 1.225 mm² in the generated DEF.
Across three corners the worst setup slack is +1.733 ns and the worst hold
slack is +0.107 ns at 20 MHz. Routed DRC errors and LVS differences are zero;
two non-critical disconnected pins and a small number of fanout/capacitance
warnings remain in the local report.

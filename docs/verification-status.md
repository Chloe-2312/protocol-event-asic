# Verification status

## Four-engine submission candidate

[Revision `90c2abc`](https://github.com/Chloe-2312/protocol-event-asic/tree/90c2abc4ae0d9cde516d5b256f556190b34b7789)
passed GDS, precheck and gate-level smoke tests in the
[artifact build](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50506559031)
and the [main branch rebuild](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50527181616).
The [test workflow](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50527181620)
also exercises the older frozen gate model for compatibility. The results below
pair the four-engine RTL with the routed netlist from the artifact build.

| Suite group | RTL | Gates | Matching trace pairs |
| --- | ---: | ---: | ---: |
| [Gate smoke scenarios](../test/test_gate_smoke.py) | 5/5 | 5/5 | 0 |
| [Base pin tests](../test/), HX711 and UART/SPI/I²C extensions | 17/17 | 17/17 | 8 |
| [Inspection and device emulation](../examples/two_roles/README.md) | 7/7 | 7/7 | 7 |
| [Concurrent engines and SPI shift](../examples/multi_engine/README.md) | 10/10 | 10/10 | 2 |
| [Host load](../examples/latency/test_latency.py) and [multi-engine latency](../examples/multi_engine/test_multi_latency.py) | 3/3 | 3/3 | 3 |
| **Total** | **[42/42](evidence/90c2abc/rtl-42.xml)** | **[42/42](evidence/90c2abc/gates-42.xml)** | **[20/20](evidence/90c2abc/traces.sha256)** |

The 42 executions per model include five smoke wrappers that repeat scenarios
from the base suite. The hosted smoke run is reported separately. Each of
the 20 JSON traces matched byte for byte, with no skipped or failed tests.
See [the evidence index](evidence/90c2abc/README.md),
[reproduction instructions](reproducing-verification.md) and
[post-route timing, area and power](multi-engine.md#routed-layout).

### Adding a protocol after layout

After the engine received a UART byte, the host replaced its program over SPI with
a 109-word HX711 reader without resetting the ASIC. The [seven transactions](evidence/3551ad5/hx711-trace.json)
include six successful reads and one timeout. The first read after the
timeout succeeded. This program was written after the first layout. It produced
the same trace on the four-engine RTL and gates.

### Trigger timing

The testbench swept input phase from 1 to 49 ns in 2 ns steps at 20 MHz.
Each case used a preloaded task, an available output and no arbitration
deferral. The 475 samples below are observations within three tests.

| Condition | Workloads × phases | Simulated edge-to-pulse delay |
| --- | ---: | ---: |
| [Host paused in an SPI transaction](../examples/latency/evidence/rtl/busy.json) | 6 × 25 | 101–149 ns |
| [Idle host, competing traffic, stalled I²C or ready input](../examples/latency/evidence/rtl/load.json) | 6 × 25 | 101–149 ns |
| [Three or four active engines with recording enabled](../examples/multi_engine/evidence/multi-latency-trace.json) | 7 × 25 | 101–149 ns |

Every pulse started 100 ns (two clocks) after the first qualifying sample.
The phase of the external edge accounts for the remaining 1–49 ns.
In the raw multi-engine trace, the labels “four protocols” and “three
protocols” count active programs. The four-program gateway uses UART RX,
SPI, UART TX and I²C. These are functional simulations without SDF, pad
or board delays. An occupied output or a lookahead reservation can defer
a pulse.

### Position windows and host traffic

The [11 scheduling workloads](timing-comparison.md) submitted 39 tasks.
The chip delivered all 37 expected pulses, recorded one expiry and reported
one conflict. The [model replay](evidence/90c2abc/pio-replay.json) tests
alternative scheduling policies against the same inputs. In a separate
[four-round replay](../test/batch-trace.json), the same ASIC produced
identical output edges with 50 host frames instead of 172. All 50 frames
were sent before or after motion.

---

## Single-engine reference

The experiments below use [revision `3551ad5`](https://github.com/Chloe-2312/protocol-event-asic/tree/3551ad5b5b7978b1c5d178d673bdc422736d2b85), built on 16 December 2026 for IHP CMOS5L, 8 × 4 tiles and 20 MHz. The [original artifact](evidence/3551ad5/commit_id.json) identifies the hardware revision. The HX711 example and the extended UART, SPI and I²C programs use its routed netlist.

## Extending the initial three examples

The first UART program transmitted a fixed byte. The SPI program used mode 0
and the I²C program probed an address. The new [assembly generator](../examples/protocols/README.md)
extends all three through software alone. The tests load real instruction
words through the host SPI pins. Device models check the peripheral pins.

| Added coverage at 20 MHz | Outcome in both functional models | Pin results |
| --- | --- | --- |
| UART RX, 8N1 at 9,600, 57,600 and 115,200 baud | 8 correct bytes, one framing fault and one timeout | [10 cases](evidence/3551ad5/uart-trace.json) |
| SPI controller, modes 0–3 at 500 kHz | 16 correct full-duplex transfers, 8 bits each | [16 cases](evidence/3551ad5/spi-trace.json) |
| I²C controller, 100 and 400 kHz, 1–2 byte register access | 13 successful reads or writes, 5 expected NACK faults and one stuck-clock timeout | [19 cases](evidence/3551ad5/i2c-trace.json) |

These are **45 scenarios inside three tests**. UART RX handles one byte per
start. These three tests cover the controller side of SPI and I²C. The target
side is tested separately below. They do not cover continuous barcode streams. A successful output means the chip sent a pulse. It does not confirm
that a camera captured an image or a pusher moved.

## Additional application simulations

The [seven paper demos](../examples/two_roles/README.md) are separate from
the 17 release tests. They cover a three-byte UART ID per start on a moving
line, a reader emulator connected to a second chip instance, and an HX711
emulator connected to a simulated controller. The host still decides which
carton to reject. The tests observe the chip's output pins.

Two further demos wire two instances of the chip pin to pin. One runs the
existing SPI or I²C controller program and the other plays the target. An
independent controller model repeats the transfers with other data and phases.
The SPI target exchanges one byte in modes 0–3 at 500 kHz. The I²C target
serves one register at 100 kHz, and at 400 kHz with clock stretching. It
ignores other addresses, refuses unknown registers and can hold SCL low.

A faster SPI target exchanges two bytes per selection at 1 MHz in all four
modes. It was tested against the controller model only and does not detect an
aborted byte. A serving I²C target answered eight transfers, from the second
chip and the model in turn, on one program start. The host read the written
bytes while the program was running.

The [trigger latency test](../examples/latency/README.md) applies 300 triggers
between clock edges while the host is silent, stopped or busy. Each preloaded task in this sweep had a free output and no arbitration delay.
All 300 pulses started 101 to 149 ns after the trigger at 20 MHz.

All of these demos pass on RTL and on the frozen routed netlist with
identical traces.

## Verification of post-fabrication programmability

Could an inspection machine add a weighing station after the chip design was
frozen? The test first decodes a UART transmission, then loads an HX711
reader over host SPI without a reset. The 109-word program reads six
24-bit values, including both signed limits, and uses 25, 26 or 27 clock
pulses to select the next conversion. A seventh transaction exercises a
missing ready signal. It issues no clock pulses, times out after 2,048
cycles and releases the pins. The following read succeeds without a reset.

All four camera triggers scheduled during a wait began two clocks after
their target encoder edges and lasted 20 clocks. The RTL and the archived
gate model produced identical [traces](evidence/3551ad5/hx711-trace.json).
This is evidence of a firmware-only extension on a frozen design in
simulation. It does not establish compatibility with every new interface.
See the [waveform checks and timing assumptions](../examples/hx711/README.md).

[Reproduce all 17 tests or select a smaller suite](reproducing-verification.md).

## Single-engine results

| Check | Result | Evidence |
| --- | --- | --- |
| Pin-level RTL regression | 13/13 passed | [Test workflow](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49738750184) |
| FPGA fixture simulation | 1/1 passed, constant and variable encoder speed | Same workflow |
| Yosys hierarchy, `check -assert` and SCC | Zero problems | Same workflow |
| GDS build | Passed. Final routing, antenna and LVS error counts are zero. | [GDS job](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49738750153/job/153222093667) |
| Tiny Tapeout precheck | 10/10 passed, including CMOS5L DRC, boundary and pin checks | [Precheck job](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49738750153/job/153240316526) |
| Hosted gate-level simulation | 5/5 passed | [Gate-level job](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49738750153/job/153240316507) |
| Original local gate regression | 13/13 passed, none skipped | [Gate results](evidence/3551ad5/gates-original.xml) |
| New HX711 test on the same routed netlist | 1/1 passed, seven transactions | [Gate results](evidence/3551ad5/gates-hx711.xml) |
| Prior local RTL regression | 14/14 passed, none skipped | [RTL results](evidence/3551ad5/rtl-full.xml) |
| Prior local gate regression | 14/14 passed in one run, none skipped | [Gate results](evidence/3551ad5/gates-full.xml) |
| Single-engine reference suite on RTL | 17/17 passed, none skipped | [RTL results](evidence/3551ad5/rtl-17.xml) |
| Additional protocol tests on the routed netlist | 3/3 passed, none skipped | [Gate results](evidence/3551ad5/gates-protocols.xml) |
| Independent GitHub rerun of HX711 | Passed on RTL and gates with Icarus 13.0. Both traces matched the archived JSON. | [HX711 job](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49867944681/job/153670104902) |

The single-engine reference suite contains 17 tests. The five hosted Tiny Tapeout
scenarios are a subset of the original 13. HX711 added one test and the
new programs added three. We ran the complete suite on RTL and verified
the same set on the frozen gate model in two groups (14 + 3). All eight
JSON traces matched byte for byte. The GDS and [precheck](evidence/3551ad5/precheck.md)
are unchanged.

## Single-engine verification approach

The central test asks whether an admitted pulse still starts at the same
encoder count when a separate serial program stalls. A simulated I²C peer
either acknowledges a probe or holds SCL low. The testbench drives and
observes only the chip pins. It checks the trigger count, delay, pulse length
and eventual GPIO release.

The extended suite runs on both RTL and the routed netlist.

| Tests | Count | What they cover |
| --- | ---: | --- |
| [`test_event.py`](../test/test_event.py) | 6 | Camera pulse during an I²C stall, host SPI traffic during the stall, four task slots and independent outputs, input capture, full program upload with UART TX, and an SPI mode-0 exchange with an independent target |
| [`test_timing_benchmark.py`](../test/test_timing_benchmark.py) | 1 | Timing workloads, including expected misses |
| [`test_chain_pins.py`](../test/test_chain_pins.py) | 3 | Linked tasks, branch outcomes, invalid links and slot reuse |
| [`test_batch_pins.py`](../test/test_batch_pins.py) | 2 | Four-round replay, result history and interlocks |
| [`test_overlap.py`](../test/test_overlap.py) | 1 | 27 combinations of input pulse width and ready-signal timing during linked actions |
| [`test_hx711.py`](../examples/hx711/test_hx711.py) | 1 | UART-to-HX711 reload, 24-bit data, clock widths, all three pulse counts, timeout and scheduled outputs |
| [`test_protocols.py`](../examples/protocols/test_protocols.py) | 3 | UART reception, all four SPI modes, I²C data, repeated START, final NACK and clock stretching |

The hosted gate job runs a [five-scenario subset](../test/test_gate_smoke.py):
the two stall cases, four slots with both outputs, program reload and SPI.
The pin monitor fails if an output sample is unresolved, so an unknown value
cannot pass as an unchanged pin.

### A fault found at gate level

An earlier netlist passed timing and the hosted tests of that time, but the
full regression on it failed six tests. Unknown bits in the stored position
windows survived reset in four-state simulation. Those registers now use their
reset pins, and the overlap scenario was added to the hosted job. The
[iteration log](design-iteration-log.md#resetting-position-windows-before-replay)
gives the trace. This was a simulation finding, not a measured silicon failure.

### Scheduling behaviour

- **Stall independence.** The camera trigger started two cycles after the
  target encoder edge at count 4200, both with a responsive I²C peer and with
  SCL held low. The [acceptance test](event-control.md#first-acceptance-workload)
  allows up to 40 cycles and requires equal delays. The observed pulse
  lasted 200 cycles. At 20 MHz these simulated
  intervals correspond to 100 ns and 10 µs.
- **Host traffic.** For the four-round workload, hardware replay reduced host
  SPI traffic from 172 to 50 frames, including setup and result retrieval.
  During execution the count fell from 129 frames to zero, with matching output
  edges. The baseline resubmits the same actions to the same ASIC each round.
  See the [batch test](../test/test_batch_pins.py) and
  [trace](../test/batch-trace.json).

## Single-engine post-route timing

Slack is in ns under a 50 ns clock constraint. Setup and hold violation counts
are zero at all three reported corners, as are the final slew, capacitance and
fanout violation counts.

| Corner | Setup | Hold | Recovery | Removal |
| --- | ---: | ---: | ---: | ---: |
| Fast, 1.32 V, −40 °C | +36.255 | +0.140 | +39.798 | +0.458 |
| Typical, 1.20 V, 25 °C | +33.926 | +0.346 | +39.780 | +0.857 |
| Slow, 1.08 V, 125 °C | +24.519 | +0.699 | +39.737 | +1.513 |

Recovery and removal are the minimum asynchronous path slacks in each corner's
`max.rpt` and `min.rpt` under `57-openroad-stapostpnr` in the GDS logs.

## Single-engine physical results

| Metric | Value |
| --- | ---: |
| Die / core area | 1.22526 / 1.20817 mm² |
| Standard-cell area | 386,924 µm² |
| SRAM macro area | 28,127 µm² |
| Estimated total power, typical corner | 3.30 mW |
| Non-critical disconnected pins | 2 |
| Critical disconnected pins | 0 |

The final power-grid report confirms that all VPWR and VGND shapes are
connected. [The exported metrics](evidence/3551ad5/metrics.csv) also show a nonzero `design__power_grid_violation`
count. It is retained from an earlier power-grid step, before routing completes
the connections described in the
[ASIC physical implementation](event-control.md#asic-physical-implementation).

## Earlier checks

- **Scheduler equivalence, 15 December.** Yosys `equiv_simple` and
  `equiv_induct` proved the scheduler RTL of that date equivalent to the checked
  policy-6, depth-8 snapshot at 2,576 compare points, with none unproven. The
  reset changes came later, so this result does not cover `3551ad5`.
- **Cloud FPGA, earlier v0.2 design.** The fixture ran on an ECP5 at 20 MHz with
  the encoder and I²C target modelled on the same FPGA. All four runs triggered
  at count 4200 with a two-clock delay and 200-clock pulse. See the
  [FPGA results](event-control.md#cloud-fpga-result).
- **Scheduler experiments.** Alternative policies, 40 MHz layouts and stronger
  queue models are recorded [separately](scheduler-experiments.md). They are not
  evidence for the submitted layout.

## Limits of the evidence

1. **No fabricated chip has been measured.** Pad, package and board delays,
   physical camera exposure and actuator travel remain unmeasured.
2. **Gate tests are functional and do not use SDF.** Static timing analysis
   covers physical delays separately.
3. **The PIO comparison is a model.** It combines an instruction-cycle model
   with official PIO documentation. A board test still needs to measure host
   service time, trigger jitter and missed windows on a physical RP2350. The
   model supports host-independent scheduling after task admission. It does not
   show lower raw edge latency, where pre-armed PIO is faster. See the
   [timing comparison](timing-comparison.md) and
   [host-busy model](host-busy-evidence.md).

## AI assistance

OpenAI Codex helped develop the design, write the HX711 firmware, UART/SPI/I²C examples and
reproduction runner, prepare test cases, interpret timing and routing
reports, debug the GitHub Actions flow and edit the
documentation. Anthropic's Claude helped revise this verification record and
the submission checklist, wrote the programs and tests in `examples/two_roles`
and the test in `examples/latency`, and helped draft the paper. The evidence for each result comes from simulation,
synthesis or the physical design reports.

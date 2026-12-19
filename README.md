# A Programmable ASIC with Independent Event Control

An inspection machine needs to read a product ID, trigger a camera and, if the
host finds a defect, reject the right package downstream. Before commissioning,
the same machine needs a way to test what happens when the reader sends a
broken frame or replies too late.

This ASIC can take either side of that exchange. **Load a program to talk to
a device, or replace the program to emulate it.** Four programmable engines
handle communication. A separate hardware scheduler tracks encoder position
and drives two timed outputs, even while a protocol program waits for a reply.

**Verified hardware [`90c2abc`](https://github.com/Chloe-2312/protocol-event-asic/tree/90c2abc4ae0d9cde516d5b256f556190b34b7789)**
· IHP CMOS5L · 8 × 4 Tiny Tapeout tiles · 20 MHz

[Architecture](docs/multi-engine.md) · [Instruction set](docs/isa.md) · [Verification](docs/verification-status.md) · [Reproduce the results](docs/reproducing-verification.md) · [GDS and precheck](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50506559031)

## What can a new program change?

| Experiment | What happened in simulation |
| --- | --- |
| [Add a weighing station after layout](examples/hx711/README.md) | The host replaced a UART program with a 109-word HX711 reader over SPI without resetting the chip. The program read 24-bit samples and selected the next conversion using 25, 26 or 27 clocks. |
| [Run an inspection line](examples/two_roles/evidence/line-trace.json) | The conveyor changed speed twice. The host selected A07 for rejection. The chip triggered photos at counts 250 and 500 and issued one reject pulse at 550 for A07. B12 passed. |
| [Emulate a faulty reader](examples/two_roles/README.md) | A second instance produced a correct ID, a wrong ID, a framing error, a late reply and silence. The receiver delivered valid frames to the host and reported framing faults or timeouts. |
| [Run four programs concurrently](examples/multi_engine/README.md) | One engine served an I²C memory while the others received UART bytes, exchanged them over SPI and returned the replies over UART. Twenty bytes crossed the gateway without host intervention. |

The [protocol examples](examples/protocols/README.md) cover UART, SPI modes 0–3
and I²C register transfers. The HX711 interface was selected after routing the
[original single-engine design](docs/verification-status.md#single-engine-reference).
The four-engine regression reproduced that experiment on the latest layout.

## How the chip works

- **Communication.** Each engine has 256 16-bit program words, 512 bytes of
  data memory and its own execution limit. Engines share eight GPIO pins
  with exclusive drive ownership and exchange bytes through mailboxes.
  A recorder captures up to 256 signal changes.
- **Event control.** The host submits a position window, pulse width, output
  and optional ready condition. The [scheduler](docs/event-control.md) checks
  four slots in parallel, resolves contention and records each outcome.
  [Task chains and replay](docs/lookahead-and-chains.md) let it handle linked
  actions and repeat a sequence for up to four rounds.
- **Host interface.** A separate [SPI port](docs/event-control.md#host-spi)
  loads programs, submits tasks and returns results. The host makes inspection
  decisions. Pulse completion confirms the electrical command.

## Verified results

| Check | Result |
| --- | --- |
| [Tiny Tapeout build](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50506559031) and [repeat build on main](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50527181616) | GDS, precheck and gate-level smoke tests passed in both runs |
| [Full local regression](docs/evidence/90c2abc/README.md) on RTL and the hosted netlist | 42/42 test executions per model, including the five smoke cases. All 20 trace pairs matched byte for byte. |
| [Trigger timing](docs/verification-status.md#trigger-timing) | 475 simulated triggers across 19 conditions, 101–149 ns from input edge to pulse and 100 ns from the first sample |
| [Position windows](docs/timing-comparison.md) | All 37 expected pulses issued within their windows across 11 workloads. One expiry and one conflict reported as expected. |
| [Four-round replay](test/batch-trace.json) | Host SPI traffic fell from 172 to 50 frames, including setup and readout. During motion it fell from 129 to zero. |
| [Routed layout](docs/multi-engine.md#routed-layout) | 69.54% core utilization, ten SRAM macros, positive setup and hold slack at all three corners |

Trigger timings are from functional digital simulation for preloaded tasks
with a free output and no arbitration delay. Static timing analysis covers
the routed design separately. The [PIO comparison](docs/timing-comparison.md)
uses a model. It evaluates missed position windows as well as response time.

## Try it

From the repository root, generate the SPI frames for the weighing station
and a camera pulse. The second command schedules task 161 in slot 0, with a
start window of counts 4200–4204 and a pulse width of 200 clocks (10 µs).

```sh
python3 scripts/event_host.py program examples/hx711/hx711.asm
python3 scripts/event_host.py task 0 161 4200 4204 200 0
```

With Python 3.11, uv, GNU Make, Bash and Icarus Verilog 13.0 installed,
run a focused RTL test or follow the [full regression instructions](docs/reproducing-verification.md).

```sh
python3 scripts/verify_release.py rtl --suite hx711
```

## Design and verification files

- [RTL](src/) · [Pin-level tests](test/) · [Assembler and wiring examples](firmware/README.md) · [Pinout](docs/info.md)
- [Physical flow](flow/README.md) · [Evidence index](docs/evidence/90c2abc/README.md) · [Submission checklist](docs/submission-checklist.md)
- [Scheduling experiments](docs/scheduler-experiments.md) · [Iteration log](docs/design-iteration-log.md) · [FPGA fixture](docs/event-control.md#fpga-acceptance)
- [FoRG attribution](third_party/forg/README.md) · [AI assistance](docs/verification-status.md#ai-assistance) · [License](LICENSE)

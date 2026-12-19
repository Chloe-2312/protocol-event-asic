# Event scheduling compared with PIO

The benchmark replays eleven workloads on the 20 MHz ASIC using SPI task
submission, encoder and readiness inputs, and the two pulse output pins.
It checks pulse width, launch position, final task status and absence of extra
pulses. Tasks are loaded before the measured interval for both architectures.
There are 39 submitted tasks. The expected outcome is 37 pulses, one readiness
expiry and one same-output conflict.

## Results

The [four-engine regression](evidence/90c2abc/README.md) reproduced the
[reference trace](evidence/3551ad5/timing-trace.json) byte for byte. The
[PIO replay](evidence/90c2abc/pio-replay.json) uses those same inputs.

| Implementation | Pulses within position window | Expected pulses missed | Unexpected pulses |
| --- | ---: | ---: | ---: |
| ASIC `90c2abc` RTL and routed gate simulation | 37/37 | 0 | 0 |
| Ordered preloaded PIO + DMA, simulated at 120 or 150 MHz | 35/37 | 2 | 0 |
| Preloaded PIO with ideal lookahead, simulated at 120 or 150 MHz | 37/37 | 0 | 0 |
| CPU dispatch to PIO, 150 MHz, 1 µs host busy and 100 ns dispatch service | 30/37 | 7 | 0 |
| CPU dispatch to PIO, 150 MHz, 2 µs host busy and 500 ns dispatch service | 12/37 | 25 | 0 |

- **Same output, different conditions.** A waits for device-ready and B can
  run at encoder count 2. When ready never arrives, the ASIC fires B and
  reports expiry for A. When ready arrives late, it fires B, then A within A's
  wider window. The same descriptor order runs A first if ready is already
  high. The ordered DMA model misses B in the two blocked-head cases. The
  ideal model that can select any eligible record matches the ASIC.
- **Fast encoder and a busy host.** In the variable-speed replay, two outputs
  trigger at each of the first two positions. The ASIC and the fully preloaded
  PIO models complete all four actions. CPU dispatch at 1 µs of host unavailability
  plus 100 ns of service completes two. In the steady replay, the same CPU
  assumptions still meet all four position windows.
- **Independent protocol and output timing.** The normal and stalled I²C
  replays produce the same four ASIC launches at the same positions and times.
  The combined SPI/I²C replay also starts the camera pulse inside an active
  host status frame at two ASIC clocks after the target edge. The models give
  PIO independent output and protocol resources, so they apply no penalty
  for the I²C stall.
- **Output contention.** The ASIC reports a conflict when an occupied output
  cannot accept an action before its window closes. A wider window permits a
  retry and completion. The largest observed release-relative latency was
  600 ns for that retry. Four actions at one position completed in two output
  pairs. Nine workloads had a worst observed launch delay of 100 ns from the
  qualifying input. The ideal preloaded 150 MHz PIO model reached 26.5 ns
  in these nine cases. Position-window completion and raw trigger latency
  capture different outcomes.

The PIO replay uses the same encoder and ready transitions. It scans every
discrete 1/6 ns clock phase for each selected frequency and sums per-workload
worst counts. The ordered baseline has one FIFO-ordered descriptor stream per
output with ideal feeding and expiry handling. The full-lookahead baseline
gives the PIO side one-cycle arbitrary selection from all pending descriptors.
This is a favorable architectural reference with no measured instruction
program for the full scheduler. CPU dispatch has a swept delay budget, allows
preparation while an output is busy, and assumes no additional DMA or memory
contention. Its busy and service parameters are hypothetical. Pad, package and
board delays are excluded. See the [RP2350 PIO peripheral model](https://www.raspberrypi.com/documentation/pico-sdk/hardware.html#hardware_pio)
for the state-machine, FIFO and DMA capabilities behind the baselines.

## Historical gate-level finding and candidate fix

The public build at `10b8633` passed its six original tests and the official
Tiny Tapeout precheck. The new staggered-lane case exposed an unknown value
on output lane 1 in four-state simulation of that routed netlist. The
waveform shows an uninitialized counter bit contributing to its decrement
path after the first lane-1 launch. This is a four-state simulation finding.

The local reset candidate initializes both lane counters and owner registers.
The original six tests and all eleven new workloads passed in RTL and in
zero-delay simulation of a freshly mapped IHP netlist. The measured timing
traces are identical across RTL before the change, RTL after the change, and
the candidate's mapped gates. An identical direct synthesis flow reported
0.112814 mm² for the baseline and 0.112767 mm² for the candidate, excluding
the SRAM macro and routing. A subsequent [combined candidate](scheduler-experiments.md)
with this fix, deadline arbitration and packed submission passed the same
traces on a local routed netlist. Official precheck applies to the public
build only.

## Reproduce

Replay the archived inputs without a simulator, then compare the model results.

```sh
mkdir -p output/timing-comparison
python3 scripts/compare_timing_traces.py docs/evidence/3551ad5/timing-trace.json \
  --json output/timing-comparison/replay.json
cmp output/timing-comparison/replay.json docs/evidence/90c2abc/pio-replay.json
```

To capture a new RTL trace, use the following commands.

```bash
mkdir -p output/timing-comparison
TIMING_TRACE="$PWD/output/timing-comparison/rtl-trace.json" bash scripts/test-local.sh
python3 scripts/compare_timing_traces.py output/timing-comparison/rtl-trace.json \
  --json output/timing-comparison/comparison.json
```

The most useful hardware follow-up is to test the same ready/encoder traces
and output windows on a Pico 2 with an optimized DMA implementation. Report
position-window misses, edge-to-output latency, jitter and CPU service.

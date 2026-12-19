# Design Iteration Log

This document records the evolving small programmable ASIC design and the
evidence used to compare it with an optimized RP2350 PIO implementation. New
architecture or layout results should be appended as a new entry; earlier
measurements must remain unchanged so that improvements and regressions are
traceable.

## Historical snapshot: v0.1 near-pin trigger baseline

**Recorded:** 2026-12-10

**Status:** routed prototype and timing-model checkpoint. This is the baseline
for the next optimization round.

### What is in the design

- One programmable protocol engine derived from the FoRG-style instruction
  interface.
- A 512-byte single-port SRAM for the loaded protocol program.
- Four operation records in the event scheduler.
- A shared position comparator that checks each record's start and latest
  allowed position.
- Two independently timed output lanes for actions such as a camera trigger
  and a reject signal.
- SPI host access for program loading, task submission, status reads, and
  result release.
- An encoder/position path and an independent protocol path. A protocol wait
  or stalled I²C transaction does not stop the scheduler or the output timers.

In the v0.1 baseline, the scheduler visited one task field per clock and spent
two clocks on each of the four records. A complete visit therefore took eight
clocks. This was an important source of end-to-end task-start latency and was
separate from the physical pad-to-pad delay measured below.

### Area

The selected high-active, near-pin layout uses **0.422117 mm²** of standard
cells and SRAM, excluding filler cells. The generated 8×4 placement core is
approximately **1.20817 mm²**, so the useful-cell occupancy is about **34.9%**.
The same useful area is about **42.2%** when compared with the competition's
nominal 1 mm² figure. The remaining placement space is not automatically
available for arbitrary logic: it also provides routing space, power-grid
space, I/O and mux infrastructure, and timing margin. Filling it blindly can
increase congestion and make the critical path slower.

### Physical timing comparison

For the common long-route, 10 pF board model used in the benchmark:

| Implementation | Estimated trigger path | Evidence status |
| --- | ---: | --- |
| ASIC, high-active near-pin | 10.5391 ns | Routed all-corner model |
| RP2350 PIO, same-board copper estimate | 11.0694 ns | Optimized WAIT/SET model plus geometric copper estimate |
| RP2350 PIO, ideal instruction path only | 10.3333 ns | No pad, package, or board delay |

The selected ASIC layout is therefore **0.5303 ns (4.8%) faster than the
same-board PIO estimate in this model**. It is not a universal physical claim:
the RP2350 pad/input aperture, connector parasitics, signal integrity, and a
fabricated ASIC measurement are not available yet. The ideal no-board PIO
number remains lower than the ASIC board-envelope estimate.

The selected layout uses a short direct rising-edge branch to the near-pin
output cells and a separate buffered branch for distant scheduler sinks. The
near-pin placement, rather than simply adding more logic, produced the main
improvement. At the tested startup phase, the qualified setup margin is
**+0.7954 ns** and the hold margin is **+0.1162 ns**. The generic flow still
reports one enable/reset recovery diagnostic; the startup phase must therefore
remain an explicit fixture assumption.

### Functional and physical evidence

- 8/8 routed functional gate tests passed for the high-active variant.
- 10/10 Tiny Tapeout official prechecks passed.
- Detailed-routing rule violations: 0.
- LVS: match.
- SRAM VPWR/VGND connectivity: checked and connected.
- The camera/output pulse completed during concurrent SPI activity and a
  stalled I²C transaction in the acceptance workload.
- The high-active layout passed the separate two-nanosecond startup-release
  functional test.
- Electrical capacitance/slew warnings remain and are recorded in the timing
  report; they are not silently treated as closed.

The historical board study is archived locally at
`output/timing-pio-benchmark/board/onchip/ONCHIP-TIMING.md`.
It uses an earlier design. For the 20 MHz release, use the
[scheduler comparison](timing-comparison.md) and [verification record](verification-status.md).
The functional interface and local acceptance workload are in
[`event-control.md`](event-control.md).

## Why the area is intentionally not filled

The current design is a minimal prototype intended to prove the separation
between protocol execution and independent event control. Its critical result
is an end-to-end timing and interference comparison, not a high-density tile.
Adding unrelated logic to reach a nominal occupancy target would consume
routing and power budget without necessarily reducing latency. The next area
should be spent only where it changes a measured bottleneck.

## Candidate improvements

These are proposals, not completed results. Each candidate must be synthesized,
placed, routed, and tested against the v0.1 baseline.

### 1. Parallel due-condition checks

Replace the single shared comparison path with a small comparator per task
record, a due/blocked bitmap, and a priority selector. This targets the
current eight-clock full scan and should reduce the delay from a satisfied
position condition to a selected output action. It is the highest-priority
candidate for improving end-to-end task latency. The area cost is additional
comparators and selection logic, and the result must be checked for routing
fanout.

### 2. Local output-drive optimization

Keep the near-pin topology and test a carefully sized local output driver or
one additional repeater per output. This targets the 10 pF board load and long
route. The expected gain is smaller than the scheduler gain because the pad,
package, and board path already dominate much of the delay. Excessive drive
strength can increase input capacitance, overshoot, and power.

### 3. Independent output ownership and timers

Give each output lane its own local ownership, width counter, and completion
state. This targets simultaneous camera and reject actions and prevents one
output's bookkeeping from delaying the other. It primarily improves worst-case
concurrency and determinism rather than the single-edge pad delay.

### 4. Startup and input-safety logic

Add dedicated reset/enable release handling and safe input/output clamping
away from the direct trigger branch. This targets the remaining generic
recovery diagnostic and makes the timing contract easier to use. The safety
logic must not be inserted into the measured fast edge unless the added cycle
or delay is included in the comparison.

### 5. More pending-operation capacity

Increase the task table only after parallel checks are evaluated. More records
help bursty workloads, but a larger table with the existing serial scan can
increase worst-case start latency. Capacity is therefore a workload feature,
not the first timing optimization.

## Next comparison plan

For every candidate, record the same fields:

1. useful area and placement-core occupancy;
2. worst setup, hold, and recovery slack across the checked corners;
3. end-to-end encoder-edge-to-output delay, including the scheduler decision;
4. output pulse-width error and simultaneous-output behavior;
5. long-route/10 pF board-model delay against the same PIO reference;
6. power, routing violations, and functional/precheck results.

The design should be considered an improvement only if it reduces the measured
worst-case latency or increases useful concurrent capacity without losing the
current functional, physical, or timing checks.

## Append-only update template

When a new version is tested, append a section with:

- date and version name;
- RTL/layout change;
- reason for the change and targeted bottleneck;
- area and occupancy;
- timing and board-model comparison;
- functional, LVS, precheck, and electrical results;
- regressions or unresolved assumptions;
- decision: keep, revise, or discard.

## v0.2 parallel condition checks and synchronized reset release

**Recorded:** 2026-12-10

### RTL changes

- Replaced the serial two-clock-per-slot scheduler path with four parallel
  position-condition checks. A per-output priority selector chooses the first
  eligible task; additional eligible tasks are marked `BLOCKED` and retried
  without letting a busy output overwrite the selected task.
- Kept the two output lanes independent. Pulse width counters and ownership
  state remain separate, so a scheduled output can start while the protocol
  engine is waiting for a peripheral response.
- Added a two-stage internal reset-release synchronizer. Assertion through
  `rst_n` or `ena` remains immediate, while scheduler and protocol state are
  released only after two clock edges. This removes the direct asynchronous
  recovery/removal path from the protected logic.

### Functional and synthesis evidence

- The pin-level RTL regression passed all four existing cocotb tests: stalled
  I²C with a concurrent camera pulse, overlapping outputs, capture/ready
  handling, and full program upload/reload.
- The MRG fixture regression passed its fixed-speed and changing-speed cases,
  including both normal and SCL-held-low I²C runs. Each produced the expected
  position, pulse width, timeout, and output isolation behavior.
- The independent Manhattan Reasoning cloud FPGA run also passed all four
  combinations: constant/variable speed × normal/stalled I²C. Each reported
  position 4200, a two-clock decision delay, and a 200-clock pulse at a 20 MHz
  design clock. This is independent FPGA evidence, not ASIC physical signoff.
- Direct IHP-cell synthesis completed with no `check -assert` failure. The
  mapped checkpoint contains 6,219 cells excluding the SRAM macro and reports
  111,999.55 µm² of mapped standard-cell area. This is a synthesis checkpoint,
  not a replacement for routed area.
- In the current acceptance workload, the scheduler decision moved from four
  clocks after the target edge to two clocks. At 20 MHz this is a 100 ns
  reduction before pad and board delay. Pulse width and timeout behavior did
  not change.

### Physical-flow results and decision

The v0.2 run completed in the LibreLane Docker image with the same IHP
SRAM/power-grid configuration as v0.1. The fixed 8×4 tile remains 1.22526 mm²
die area and 1.20817 mm² core area. The current RTL occupies 186,867 µm² of
standard cells plus a 28,127.1 µm² SRAM macro, or 214,994.1 µm² of useful
instances (17.80% core utilization). The v0.1 useful-instance area was
422,117.1 µm² (34.94%), so this version is smaller in the same wrapper.

All three corners have positive setup and hold slack. The worst setup slack is
1.7334 ns at the slow corner and the worst hold slack is 0.1073 ns at the fast
corner. Both setup and hold violation counts are zero. Routed DRC errors and
LVS differences are zero, and the final gate-level regression passed 4/4
tests. Estimated total power is 0.00601 W in the configured activity model,
versus 0.01476 W for v0.1.

The final artifacts are in `output/optimization-v1/final/` and the detailed
corner reports are in `output/optimization-v1/timing/`. Two non-critical
disconnected pins remain in the report. IR-drop analysis ran without a
`VSRC_LOC_FILES` source-location file, so it is not treated as signoff. The
official Tiny Tapeout precheck also remains a separate task: the local attempt
was blocked by missing `klayout` and `yowasp-yosys`, and should be run through
the supported Tiny Tapeout action or precheck container.

## Follow-up signoff check

**Recorded:** 2026-12-11

- Re-ran the RTL source compilation for the chip and FPGA tops with Icarus;
  both compile without errors. The Yosys hierarchy, `check -assert`, and
  zero-SCC checks also pass.
- A fresh `scripts/test-local.sh` run completed with 4/4 RTL cases passing,
  including stalled-I²C overlap, independent outputs, synchronized input
  capture, and full program reload. A separate `TARGET=mrg` run completed with
  1/1 case passing for both constant and variable speed; normal and stalled
  I²C produced position 4200, a two-clock delay, and a 200-clock pulse.
- An earlier sandbox attempt was blocked before simulation by a temporary DNS
  failure while fetching the pinned packages; rerunning with the approved
  dependency path removed that environmental issue.
- No RTL or physical artifacts were changed in this follow-up. The remaining
  signoff items are the official current-commit Tiny Tapeout precheck, review
  of the non-critical SRAM/disconnected-pin and fanout/capacitance warnings,
  and—if required for a board-level claim—an IR-drop run with source-location
  files and the pad/10 pF end-to-end timing model.

## v0.3 timing comparison against a PIO baseline

**Recorded:** 2026-12-11

The current RTL was compared with an instruction-cycle PIO model using the
same preloaded position-trigger workload. The current ASIC acceptance test
reports a two-clock decision at the configured 20 MHz clock, or 100 ns. The
normal and stalled-I²C cases produce the same result, so the protocol engine
does not add delay to an already admitted scheduled output.

The PIO reference is faster for a pre-armed trigger: the ideal WAIT/SET model
at 120 MHz responds in 1–2 PIO clocks (8.3–16.7 ns). A denser two-state-machine
model at 150 MHz measured 33.3–40.0 ns, while the 60 MHz synchronous ASIC
timing probe measured 33.3–50.0 ns. These are model comparisons, not a claim
of a physical Raspberry Pi measurement.

**Decision:** the current ASIC does not beat an optimized, preloaded PIO in
raw edge-to-output latency. Its defensible benefit is independence after task
admission: the scheduler can keep a fixed response bound while the protocol
engine is waiting and while the host is not servicing the event. A future
comparison must therefore include host-busy and protocol-stall intervals, not
only an already-prepared WAIT/SET path. A source-edge launch path could reduce
raw latency, but it would introduce an asynchronous clock/rearm contract and
loss of exact fabric-clock pulse width; it is not integrated into the safe
default without a separate timing and physical-validation pass.

## v0.4 host-busy comparison

**Recorded:** 2026-12-11

The host-busy question was evaluated with a separate architectural workload
model in [`scripts/compare_host_busy.py`](../scripts/compare_host_busy.py). The
task is admitted before the busy interval in all three cases, so the comparison
does not give the ASIC an unfair advantage by requiring it to accept a task
while the host is unavailable. The model uses a five-clock output window, a
two-clock ASIC scheduler launch, a one-clock pre-armed PIO `WAIT/SET` launch,
and four host-service clocks for the CPU-managed PIO path.

The result separates two different baselines:

| Host busy interval | ASIC delay / result | Pre-armed PIO delay / result | CPU-managed PIO delay / result |
| ---: | --- | --- | --- |
| 0 clocks | 2 / pass | 1 / pass | 4 / pass |
| 1 clock | 2 / pass | 1 / pass | 5 / pass |
| 2 clocks | 2 / pass | 1 / pass | 6 / miss |
| 4 clocks | 2 / pass | 1 / pass | 8 / miss |
| 8 clocks | 2 / pass | 1 / pass | 12 / miss |
| 16 clocks | 2 / pass | 1 / pass | 20 / miss |
| 32 clocks | 2 / pass | 1 / pass | 36 / miss |

The result is not dependent on choosing exactly four PIO service clocks. With
the same five-clock output window, the ASIC model leaves three clocks of
output-window slack. Its post-admission path incurs no host-busy delay in this
model. A CPU-managed PIO path would
tolerate at most four busy clocks if service cost were one clock, three if it
were two, one if it were four, and none if it were eight. The script records
this service-cost sweep in `output/host-busy-comparison.json` when run.

This is evidence for a conditional claim, not a physical speed claim. A fully
pre-armed PIO remains faster and is unaffected by host load. The ASIC is better
than the CPU-managed PIO path when the host must react to an event, refill a
FIFO, or re-arm a DMA transfer during the trigger window: after task admission,
the ASIC's scheduler and output lane do not wait for host service. The model
must be followed by an RTL/board experiment that drives host SPI traffic and a
busy-host workload while an encoder edge and a stalled I²C transaction occur at
the same time. The measured comparison must report edge-to-output latency,
jitter, missed windows, and host service cycles.

### RTL host-traffic stress result

The pin-level regression now includes eight complete host-SPI status reads while
the I²C probe is stalled and the camera task is due. The new test passed: one
camera pulse started within the existing 40-clock acceptance bound, held for
200 clocks, no reject pulse was emitted, and the protocol later entered the
timeout state. This is direct RTL evidence that concurrent host transactions
and a blocked protocol do not disturb an already admitted scheduled output; it
is not yet a measurement of a physical RP2350 CPU under load.

## Submission regression, 2026-12-12

- Added a GPIO SPI mode-0 program and an independent simulated target.
  The engine sends `0xA6`, receives `0x69`, and releases its pins after
  deasserting CS. The existing instruction set and RTL implement the example.
- Placed the encoder edge inside the selected host SPI status frame. The
  camera output starts before the end of that frame with the I²C engine
  still busy.
- Verified six pin-level RTL cases and the fixed/variable-speed FPGA fixture.
  The [verification status](verification-status.md) links the official
  Tiny Tapeout evidence for this branch.

## Matched PIO workloads and lane reset candidate, 2026-12-12

Eleven ASIC pin-trace workloads exercised 39 records. All 37 expected pulses
were emitted within their position windows and the two expected failures
were recorded. A fixed-order per-output PIO/DMA model missed two pulses
behind a readiness-gated head. An ideal PIO model with arbitrary descriptor
selection matched all 37 pulses and triggered faster. The CPU-dispatch sweep
quantifies when host service matters. See [the comparison](timing-comparison.md).

The new staggered-output workload exposed a four-state unknown in the
released routed netlist. A local reset change initializes both lane counters
and owners. The release and candidate RTL produced identical traces, and the
candidate's freshly mapped gates reproduced those traces and passed the
original tests. See the subsequent combined candidate below for local layout.

## Task ordering, admission and clock experiments, 2026-12-12

- Compared five policies over 646 workloads. Deadline ordering with shorter
  pulse ties reduced misses from 471 to 359. A two-bit host insertion index
  matched this behavior with 7.1% less mapped area on the packed build.
  The host must keep track of rank until each result is released.
- Tested 80 four-task SPI batches while the encoder advanced. Across the
  same 80 requested actions per method, packed plus pipelined admission
  met 52 windows versus 16 for original upload. This is a synthetic stress
  test of admission, not a comparison against a physical RP2350.
- Routed policy 3 plus packed upload at 20 and 40 MHz. Both local builds
  passed timing, detailed routing and LVS. The netlists were byte-identical.
  The common routed netlist passed nine regressions and two additional tests.
  A frequency sweep on extracted RC went negative at 52 MHz.
- Retained the release settings. Consider the 40 MHz policy 3 candidate when
  host-independent ordering matters. Use fixed slots and pre-sort if all
  tasks are known. The ranked policy still needs its own layout.
  The [full comparison](scheduler-experiments.md) includes the stronger PIO
  models, 10,000 extra modeled workloads and reproduction commands.

## Submission candidate: policy-6 lookahead with bounded chains and replay

**Recorded:** 2026-12-15

The final candidate fixes the configuration used for submission rather than
leaving experimental parameters implicit: 20 MHz, policy-6 width-aware
lookahead, four linked-task rounds, packed task upload, two independent output
lanes, and the 512-byte IHP SRAM program store. The default RTL regression now
exercises all of those features and passes **13/13** tests.

The candidate was rerun through the full local LibreLane flow. Detailed
routing converged to zero violations, LVS matched with zero errors, and all
three timing corners had zero setup/hold violations. The final metrics are:

| Metric | Result |
| --- | ---: |
| Clock constraint | 50 ns (20 MHz) |
| Worst setup slack | +24.603 ns |
| Worst hold slack | +0.0458 ns |
| Die/core area | 1.22526 / 1.20817 mm² |
| Standard-cell instance area | 362,504 µm² |
| SRAM macro area | 28,127 µm² |
| Reported total power | 3.21 mW |
| Final route violations | 0 |
| LVS errors | 0 |

The local configuration skips Magic/KLayout DRC, so the physical result is a
submission candidate rather than a claim of official DRC signoff. The official
Tiny Tapeout GDS/precheck action is still the required final gate. The PIO
comparison remains a matched architectural/board model, not a fabricated
RP2350 measurement; its strongest result is the conditional host-busy benefit,
while pre-armed PIO remains faster in raw edge latency.

## Hosted build and hold repair (2026-12-16 UTC)

The [first routed hosted build](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49707437735)
reported three hold violations, worst slack −0.030 ns. The placement
and global routing hold repair margins were increased from 0.10/0.05 ns
to 0.25/0.20 ns. The clock constraint remains 50 ns.

The live log stopped updating during Yosys resource sharing. The archived
[job log](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49718640120/job/153156528098)
shows synthesis completed and detailed routing had begun before cancellation.
The release uses the unmodified LibreLane image. An experimental fast
sharing option was removed because the log delay did not establish a
synthesis bottleneck.

## First action after reset (2026-12-16 UTC)

The [hosted build at 259f37f](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49722467464)
closed timing, but both gate tests that required a camera pulse failed.
In a reduced simulation of the downloaded netlist, a single task was
accepted in slot zero with a start window of counts 2–6 and a width of
200 clocks. At count 2, unknown bits in the stored target propagated
into the launch decision. The testbench had treated unresolved UO samples
as unchanged, so the reported symptom was a missing edge.

Reset now initialises the staging register and all four task records,
including the position fields used by replay. The pin monitor fails on
an unresolved UO sample. The reduced test on a locally mapped netlist
then observed pending, running with UO0 high, and complete with UO0 low.
The new layout must pass the original two stall tests with the 4200-count
target. The workflow timeout was raised to 100 minutes to allow for
routing variability without changing the clock or signoff criteria.

## Resetting position windows before replay

[9d7313d](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49730462042)
passed the four hosted gate tests, including the two stall cases. Running
the full 13-test suite on its downloaded netlist exposed six further
failures. In the overlap test, bit 7 of slot 2's target remained unknown
during reset. Tracing the gate inputs showed reconverging paths from Q
and its inverse through the replay adder and synchronous clear logic.
Four-state simulation could not resolve the bit. This is a simulation
finding, not evidence of a measured silicon failure.

The target and latest-position registers now use their clear pins. The
wrapper drives reset from the second synchroniser stage to avoid a direct
external deassertion path. All four slots and both pulse outputs are now
exercised in the hosted gate job. The clock target remains 20 MHz.

## Demonstrating a new interface after layout (16 December 2026)

Revision [3551ad5](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49738750153)
passed the five hosted gate scenarios and all ten prechecks. The complete
original suite then passed on its routed netlist, including the six cases
that failed on the previous layout. The worst setup and hold margins at
20 MHz were +24.519 ns and +0.140 ns.

We froze that netlist and used the existing assembler to add a two-wire
[HX711 scale reader](../examples/hx711/README.md). Switching from UART to the
new program required a host SPI upload. The 24-bit samples, clock counts,
timeout and concurrent camera triggers agreed between RTL and gates. The
[release runner](reproducing-verification.md) checks the netlist digest and
uses a temporary simulation directory to keep prior results intact.

## Adding bidirectional examples without changing the layout (16 December 2026)

The initial UART transmitter, SPI mode-0 exchange and I²C address probe
demonstrated three interfaces. We then added [a firmware generator and
independent pin tests](../examples/protocols/README.md) to the same frozen
20 MHz design. Its largest program uses 199 of the 256 instruction words.

The first two-byte I²C test caught a real firmware error. After ACK the
controller was still driving SDA low until the next clock rose. This could
hide a high first bit. Releasing SDA during the low phase fixed it. We also
increased the Standard-mode repeated START setup from 4.6 to 5 µs. The
tests now check SDA stability on the rising edge and the START setup time.
When a peer holds SCL low for 37 extra clocks, the four-clock poll loop
observes release after 40. The tests check those three extra high clocks
separately from the 37 extra low clocks.

The [verification record](verification-status.md) distinguishes the three new
tests (45 scenarios) from the earlier 14. No changes were made to the
assembler, chip RTL, layout or host SPI interface.

## Routing the four-engine design (18 December 2026)

The post-route connectivity check failed on VPWR for the first macro positions,
because no standard-cell rail reached the supply of the SRAM arrays. Moving the
ten macros 18.9 µm inward fixed this. A separate geometric check confirmed every
SRAM supply pin.

The next layout passed routing DRC, LVS, setup, hold, precheck and all gate
tests. It still had one antenna violation and slew, capacitance and fanout
violations. The flow had assumed about half the wire capacitance found by
extraction. Using fitted values from the start added so many cells that the
design did not route. `librelane_plugin_repair.py` now uses them only in a second
repair pass, with small margins. That pass also places a strong buffer beside
SRAM inputs with a weak or distant driver. `flow/dpl.tcl` selects the diamond
search legalizer, because the default one left overlaps.

## Antenna repair of the four-engine design (19 December 2026)

The first detailed route of the new layout reached zero errors, with 124 antenna
violations. The standard repair then stalled for hours at five errors. It inserts
diodes, but it also rewrites route plans, and the new plans led through a
crowded area.

Two attempts did not solve this. Less routing capacity in the crowded area cut
the estimated worst hold slack from 0.65 ns to between 0.04 and 0.29 ns. Adding diodes in
small groups worked for most nets and failed for a few long ones.

Keeping the original route plan of every repaired net did work. One round took
the violations from 124 to four with no routing errors, and a second left two.
More diodes did not help these two. The gate was connected to a long Metal2 wire
before its diodes were. Moving one column of each net to Metal4 removed both
violations. The method is now `flow/route_antennas.tcl`. It chooses the diodes in
a separate process, because `repair_antennas` also changes the plans of other
nets in the database.

The result has no routing, antenna, LVS, capacitance, setup or hold violations.
One net exceeds the slew limit in the slow corner, and five outputs exceed the
fanout limit. Precheck and all gate tests pass.

## Four-engine timing and verification closure (19 December 2026)

Revision [`90c2abc`](https://github.com/Chloe-2312/protocol-event-asic/tree/90c2abc4ae0d9cde516d5b256f556190b34b7789)
keeps four task slots and two independent outputs. The final routing
steps split high loads and account for antenna diodes when checking fanout.
The [hosted build](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50506559031)
and [repeat on main](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50527181616)
passed GDS, precheck and gate smoke. The [routed results](multi-engine.md#routed-layout)
show zero slew, capacitance and fanout violations across all three corners,
with minimum setup and hold slack of +22.679 ns and +0.331 ns at 20 MHz.

The [full verification record](evidence/90c2abc/README.md) pairs the
first hosted netlist with the RTL. All 42 executions passed on each model
and all 20 trace pairs matched. The two latency sweeps cover 475 triggers.
A clean local rebuild reproduced the netlist exactly and the GDS up to
timestamps. The hosted precheck is the sign-off record.

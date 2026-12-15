# When does independent event control help?

Local experiments, 12 December 2026. The public competition build is unchanged.

**Use the independent scheduler for jobs whose readiness can change after submission.**
A blocked request can stay pending while a second eligible request uses the
same output. With a predictable sequence, a preloaded queue works just as well.
The strongest practical improvement in these tests was getting descriptors
onto the chip earlier. Faster arbitration cannot recover a missed submission.

## A concrete test with two possible outcomes

A controller submits two actions on one output, then stops issuing commands.
A needs a qualifying signal and can start at position 1 or 2. B always needs
to start at position 2. Its pulse occupies that entire position. If the
signal is already high, A fits before B. If the signal never arrives, B
must still run and A must expire. The two requests are identical in both
runs. The host cannot know at submission which history it will see.

The full-chip test used successive position durations of 20/20, 100/50,
50/100, 200/100 and 100/200 µs. A's width was half the first duration.
Each pair of histories has three useful pulses in total.

| Implementation | Useful pulses across five pairs |
| --- | ---: |
| ASIC pin-level RTL and zero-delay routed netlist | 15/15 |
| Best single fixed queue order per pair, 120 or 150 MHz model | 10/15 |
| Two independently selectable queue heads per output, same model | 15/15 |

A first can block B if the qualifying signal stays low. B first leaves no
time for A if the signal arrives early. Both orders were tested for each
pair. An implementation that skips a blocked head can match the ASIC.
A further 48 pairs varied lane, pulse width and position duration at the
scheduler interface and reproduced that distinction.

## What improved in the ASIC

The benchmark submits 2,575 actions across 646 deterministic workloads,
including bursts, variable speeds, readiness changes, one-output contention,
counter wrap and six directed examples. All tasks are admitted before the
first measured position. The scheduler must **start** within an inclusive
position window and finish the full pulse, which can extend past the window.
The test checks IDs, launch times, widths, stored positions and terminal states.
An independent Python replay checks each trace. A separate offline search
can deliberately idle a lane because it knows the future.

| 20 MHz policy | In window | Missed | Workloads better / worse than fixed slots |
| --- | ---: | ---: | ---: |
| 0. Fixed slot order | 2,104 | 471 | — |
| 1. Earliest latest-start position, compare at launch | 2,197 | 378 | 96 / 6 |
| 2. Same rule, compare on admission | 2,197 | 378 | 96 / 6 |
| 3. Compare on admission, shorter pulse first for ties | 2,216 | 359 | 113 / 6 |
| 4. Host specifies insertion order using the same criteria | 2,216 | 359 | 113 / 6 |
| Offline ceiling at 20 MHz | 2,256 | 319 | — |

Policies 3 and 4 cut missed starts by 112, or **23.8%**, against policy 0.
They matched each other on every launch cycle and state. Policy 3 won 113
workloads and tied 527. It lost six, including a case where an urgent long
pulse crowded out a short one. Merely choosing the earliest deadline does
not maximize the number of starts. The metric assigns every action equal value.

### How much sorting belongs in hardware?

| Host knowledge at slot assignment | Fixed slots, sort the known prefix then append | Hardware ordering | Host insertion index |
| --- | ---: | ---: | ---: |
| Entire batch known | 2,216 | 2,216 | 2,216 |
| Final request unknown | 2,154 | 2,216 | 2,216 |
| Final two requests unknown | 2,114 | 2,216 | 2,216 |

This tests incomplete information at assignment. All requests still arrive
before the measured windows. The append strategy does not reserve priority
slots. A separate moving-encoder test inserted a more urgent request after
count 1, including across wrap. Fixed order could also serve both jobs when
a better slot had been reserved. The design trade-off is where to maintain
the ordering as new requests arrive.

Policy 4 keeps two bits of rank per slot plus an occupancy count. Under this
policy alone, the TASK_SUBMIT data byte accepts 1–4 for insertion positions
0–3. Zero appends. Indices past the end append as well. Each insertion shifts
ranks, leaving task IDs and storage in place. Released entries leave the order.
The host must track accepted but unreleased slots, including completed records,
and supply a consistent index. Use an unwrapped time base when sorting across
counter rollover. The host helper accepts `task ... --packed --insert-at 0`.
An RTL test visited all 65 possible ordered subsets of four slots and checked
256 legal insert choices and 196 removals. An end-to-end SPI test also checked
invalid ranks, occupied slots, retained results and reuse in RTL and mapped gates.

## Admission under host delay

Packed commands `0x40`–`0x46` carry two descriptor bytes per frame.
`0x47` carries the flags and a zero pad. A single submission through
acknowledgement falls from 17 to 10 frames, or **253.3 to 149.0 µs** at the
same 20 MHz chip clock and simulated SPI cadence. A moving test at position
14 changed from expiry to one correctly timed 13-cycle pulse. CRC rejection,
nonzero padding, incomplete writes and mixed formats were tested.

A second pin-level RTL test used four actions per batch, alternating outputs.
One encoder step took 10 µs and each allowed start window was one step wide.
Action spacing was 150, 200, 250 or 300 µs. The host started submitting
0, 50, 100, 200 or 400 µs after motion began. These are deliberately demanding
synthetic settings. The pipeline clocks out the previous command response
with the next write and uses one final no-op. No host service time is charged
between frames. Readback and release follow the batch.

| Same 20 workloads per format | Four uploads including final response | On-time actions out of 80 |
| --- | ---: | ---: |
| Original byte writes | 1,013.2 µs | 16 |
| Original, pipelined | 968.5 µs | 17 |
| Packed byte pairs | 596.0 µs | 49 |
| Packed, pipelined | 551.3 µs | 52 |

For 200 µs spacing with a 50 µs host delay, the original format missed all
four and packed upload met all four windows. At 150 µs spacing with a
100 µs host delay, even pipelined packed upload missed all four. This is
admission latency, not a measured CPU-cycle saving or sustained production rate.

## Stronger PIO comparisons

The [eleven pin-level traces](timing-comparison.md) establish that an ideal
prearmed PIO model has shorter raw trigger latency. The new experiment asks
a different question. Once signals are synchronized, how many actions can
each scheduling rule serve? Both sides start with all descriptors available.
A model can launch on the first eligible clock, with perfect feeding, expiry
handling and no CPU cost. Each output has a one-clock low gap between pulses.
Widths are rounded up to whole cycles. The 120 MHz clock represents every
50 ns width exactly. Time zero is aligned. No pad or synchronizer penalty
enters these capacity results. PIO figures are queue models without an
RP2350 instruction program or board measurement.

| Same 2,575 actions | In window |
| --- | ---: |
| 20 MHz fixed-order ASIC RTL | 2,104 |
| 40 MHz fixed-order ASIC RTL | 2,134 |
| 20 MHz ASIC RTL, policy 3 or 4 | 2,216 |
| 40 MHz ASIC RTL, policy 3 or 4 | 2,232 |
| 120 MHz model, per-output FIFO in submission order | 1,847 |
| 120 MHz model, FIFO sorted by target position | 2,204 |
| 120 MHz model, FIFO sorted by latest start then width | 2,217 |
| 120 MHz model, separate gated and ungated heads sorted by latest start | 2,230 |
| 120 MHz model, arbitrary eligible selection using policy 3 | 2,242 |

The 40 MHz ASIC beats the split model in 23 workloads and loses 21. The
two-action net difference is too small for a broad superiority claim.
With equal access to all descriptors, the faster reference completes ten
more. A 150 MHz replay produced the same aggregate counts as 120 MHz.
The strongest effect was conditional readiness. On those 160 workloads
the 40 MHz ASIC completed 416, the deadline FIFO completed 403, and both
split and full lookup completed 416.

### Independent model check at longer time scales

Another seed (20261212) generates 2,500 four-action cases per group with
20–200 µs encoder steps. Widths are 2–15 µs in the spaced group and
2–150 µs elsewhere. These **10,000 extra cases use models on both sides**.
Every group contains 10,000 requested actions. The count includes requests
whose qualifying signal never appeared, so a non-start need not be a fault.

| Group | 40 MHz lookup | 120 MHz target FIFO | 120 MHz deadline FIFO | 120 MHz split by readiness, deadline order | 120 MHz lookup |
| --- | ---: | ---: | ---: | ---: | ---: |
| Spaced | 10,000 | 10,000 | 10,000 | 10,000 | 10,000 |
| Bursts | 9,839 | 9,805 | 9,810 | 9,810 | 9,839 |
| Conditional | 6,427 | 6,076 | 6,168 | 6,420 | 6,427 |
| One output | 9,778 | 9,723 | 9,676 | 9,676 | 9,778 |

The conditional group gained 259 actions over deadline FIFO. Splitting that
FIFO by readiness recovered 252 of them. For well-spaced tasks this benchmark
provides no throughput reason to choose a custom chip.

## Cost and timing

Yosys mapped each option with the same IHP typical library. Values exclude
SRAM, physical buffers and routing. The first two columns refer to the
same RTL revision, including the optional host-rank feature.

| Arbitration | Original upload, mm² | Packed upload enabled, mm² |
| --- | ---: | ---: |
| Fixed slots | 0.11263 | 0.11600 |
| Compare at launch | 0.11810 | — |
| Compare on admission | 0.11916 | — |
| Hardware deadline and width | 0.12375 | 0.12656 |
| Host insertion rank | 0.11531 | 0.11755 |

Host rank plus packing costs 4.4% more mapped area than the original and
7.1% less than full hardware ordering plus packing. It shifts ordering work
to the host. That cost has not been measured on the RP2350.

### Routed candidate

The local LibreLane runs use the earlier policy 3 plus packed snapshot,
before the separate policy 4 experiment. Both use the 8 × 4 template,
one 512-byte SRAM and the same synchronized inputs. The final netlists have
identical SHA-256 hashes. The zero-delay gate regression passed 9/9, including
the previously problematic staggered second output. The paired-window test
and the extended phase sweep passed separately. Replaying the latest
policy 3 source gave the same eleven timing traces as the routed candidate.
The rank variant has mapping and functional evidence only.

| Clock | Worst setup slack | Worst hold slack | 22 simulated edge phases | Typical power estimate |
| --- | ---: | ---: | ---: | ---: |
| 20 MHz | +25.942 ns | +0.0877 ns | 100.1–149.9 ns | 2.06 mW |
| 40 MHz | +5.757 ns | +0.0894 ns | 50.1–74.9 ns | 4.06 mW |

Power is a vectorless tool estimate. Both runs reported zero detailed-routing
violations, zero antenna violations, matching LVS and final connectivity
for VPWR and VGND. An early power-grid check reported disconnected shapes
before the SRAM stripe extension. No voltage-source locations were specified
for IR drop. Full Magic and KLayout DRC were disabled in the template.
The experimental GDS has not passed the separate official competition precheck.
Standard cells plus SRAM occupy 0.22065 + 0.02813 = 0.24878 mm², or about
20.6% of the 1.20817 mm² placement core excluding filler. The template die
rectangle is 1.22526 mm².

Rechecking the **same 40 MHz routed netlist** with extracted parasitics at
three corners and fixed 5 ns input/output delays gave these worst setup slacks.

| MHz | 40 | 45 | 48 | 50 | 52 | 55 | 60 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ns | +5.757 | +2.980 | +1.591 | +0.757 | −0.012 | −1.061 | −2.576 |

The 50 MHz digital sweep measured 40.1–59.9 ns, with the same 200 ns pulse as
20 and 40 MHz. RTL and zero-delay gates agreed on all 66 phase samples.
The sweep excludes physical I/O, board delay and metastability. No new layout
was built at 50 MHz. **40 MHz is the performance candidate** with more timing
margin. Recalculate firmware delays, pulse widths, timeouts and SPI cadence
before changing the release clock.

## Reproduction

Run from the repository root with Icarus, Python and cocotb. The scripts
write to `output/deep-experiments`. Set `FORG_TEST_PYTHON` to an existing
cocotb Python environment if desired.

```bash
bash scripts/run_scheduler_experiments.sh
PDK_ROOT=/path/to/pdk bash scripts/map_scheduler_variants.sh
```

For the two local layouts, select arbitration 3 and packed upload 1 in a
staged top-level copy and set the template period to 50 or 25 ns. The
extracted-clock script reads the 25 ns LibreLane run mounted at `/route`
and the PDK at `/pdk` with `CORNER` and `MHZ` environment variables.
The default project parameters remain fixed-order and legacy upload.

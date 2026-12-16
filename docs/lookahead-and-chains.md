# Lookahead scheduling and hardware task chains

Local experiments on 12 December 2026. The competition defaults are unchanged.

A camera trigger can occupy a pulse output long enough to block a second,
more urgent trigger on the same output. The controller now looks at the next
encoder position before starting a flexible pulse. It can also choose a
follow-up or fallback locally, then replay the same four-record recipe at a
fixed pitch. These functions work independently of the programmable serial engine.

**Best total completion rate in the tested mixes: policy 8.** Its shorter
pulses sometimes displace more urgent work. For a machine where a missed
one-position action is especially costly, test policy 9 separately. There
is no demonstrated advantage over every optimized PIO implementation.

## What the circuit does

- **Reservation.** Policy 6 starts with earliest latest-start position, breaking
  ties by pulse width and slot. If a ready, single-position action is due on
  this output one encoder count ahead, defer a pulse at least as long as the
  configured step interval if its deadline is later than that next count.
  With a stopped belt, the reservation decays two configured intervals after
  the last step. Position-dependent operations can still wait for motion.
- **Other policies.** Policy 5 ignores width. Policy 7 estimates the threshold
  from the preceding encoder interval. Policy 8 starts from 6 and allows
  a candidate due one count later to pass the current winner if it saves
  at least one nominal interval of pulse time. Pairwise width comparisons
  are computed on admission. Policy 9 also protects the next two single-position
  starts from long pulses, even if a wider-window job expires in the process.
  It disables overtaking when the current winner has only one possible position.
  These are build options. Setting the interval to zero disables lookahead.
- **Task chains.** Load a parent before its children. A child waits for
  completion of the parent's pulse or for expiration/conflict, depending on
  its branch flag. An unmatched branch becomes SKIPPED and propagates that
  outcome. The child's own window can expire while it waits. Pulse completion
  does not confirm a successful exposure or a mechanical movement.
- **Replay.** Four future records can be reused for up to four or eight
  rounds. All four must finish before the next round is armed. All target
  positions and latest starts advance by a common encoder stride. The circuit
  saves four 3-bit states and four 32-bit launch positions per round. Eight
  rounds use 1,120 history bits. There are still only four simultaneous slots.
  This assumes nonoverlapping products with a known pitch. A late round can
  cause the next one to expire.

## Test 1. Missed starts on two outputs

A miss means no pulse started in the inclusive position window after the
task's external ready requirement could have been met. Width is checked
separately. Each pulse requires one low clock before the next on that lane.
All records are admitted before motion starts. The comparison starts from
the same synchronized signals and excludes pad, board and upload delays.

The development mix contains 1,646 batches and 6,575 requests. Of those,
482 never became ready within the window, leaving 6,093 eligible starts.
A separate random mix has 1,000 batches, 4,000 requests and 3,630 eligible
starts. It contains no constructed reservation pairs. Both mixes include
bursts, variable motion and wraparound. A narrow task can start at only one
encoder position. It is included in the total. Lower numbers are better.

| Implementation | Development misses / 6,093 | New misses / 3,630 | New narrow misses / 940 |
| --- | ---: | ---: | ---: |
| 40 MHz RTL 3, earliest deadline and short ties | 431 | 516 | 188 |
| 40 MHz RTL 5, reserve regardless of width | 165 | 514 | 139 |
| 40 MHz RTL 6, width-aware reservation | 154 | 500 | 139 |
| 40 MHz RTL 7, measured interval | 154 | 498 | 140 |
| 40 MHz RTL 8, short pulse can pass | **147** | **464** | 156 |
| 40 MHz RTL 9, protect narrow windows | 174 | 499 | **110** |
| 120 MHz model, FIFO sorted by deadline | 208 | 554 | 107 |
| 120 MHz model, gated and ungated FIFO heads per output | 204 | 528 | 108 |
| 120 MHz model, best static order at nominal speed | 218 | 468 |  |
| 120 MHz model, full lookup with policy 6 | 148 | 488 |  |
| 120 MHz model, full lookup with policy 8 | 142 | 451 | 151 |
| 120 MHz model, full lookup with policy 9 | 170 | 489 | 110 |

The PIO-style service models assume descriptors arrive for free. The static
planner searches all permutations per output at nominal speed with ready high.
The full-lookup models give PIO the same scheduling decisions with no
instruction cost. They are useful counterfactuals. No claim is made that
this dynamic search fits in a PIO state machine. At the measured time scales,
the faster modeled low gap can break a tie. The 150 MHz results are also in
the CSV. No CPU-cycle estimate follows from these queue models.

The difference is workload dependent. In the new gated subset, policy 8
misses 35 of 630 versus 42 for the split queues and 84 for static planning.
On the one-lane subset the planner misses 195 of 1,000 versus 218 for
policy 8. Across the new mix, policy 8 reduces misses by 12.1% relative
to the split queues but only four starts separate it from static planning.
Including unready requests, policy 8 leaves 834 of 4,000 incomplete versus
898 for the split queues. Treat the large development-set gain as a stress
result. The independent test is the more useful estimate for this workload.

The configured interval matters. In the development model, halving the seed
in policy 6 raised misses from 154 to 297. Doubling it raised them to 183.
The original 646 cases use an assumed 500 ns step. Other development and
validation batches use a specified nominal interval and varying actual motion.

### Longer-duration model check

In a fresh 10,000-batch model run (seed 27182818), nominal step times span
20–200 µs and actual intervals vary from about half to 1.5 times nominal.
Of 40,000 submissions, 36,450 could become ready. Policy 8 missed 1,272
versus 1,493 for split queues. Among the 9,049 narrow jobs, policy 8 missed
429, policy 9 missed 333 and split queues missed 323. Matched strategies at
40 and 120 MHz tied on this mix. The earlier 31415926 set was used during
design exploration. Both sets are model-only and are reported separately.

## Test 2. PIO instruction replay and host involvement

The [single-SM emulator](https://github.com/NathanY3G/rp2040-pio-emulator)
runs encoded PIO v0 instructions at a modeled 120 MHz. The controller uses
40 MHz RTL with SPI-loaded records. GPIO input synchronization is modeled
with two clocks. The PIO programs are tailored to each fixed recipe and
have no run-time CPU dispatch. This is an instruction experiment with
ideal DMA service, not an RP2350 board test. See the
[Raspberry Pi PIO SDK](https://www.raspberrypi.com/documentation/pico-sdk/hardware.html#hardware_pio).

1. **Conditional response.** A starts at position 1 if ready. On success,
   B runs at 2 and a follow-up at 3. Otherwise only a fallback runs at 2.
   In 24 histories, both implementations met 44 of 48 external pulse
   windows. Four cases deliberately offered just 25 ns of lead time.
   Internal status reported success in those cases, so external edge scoring
   is required. The current logic does not detect every physically late pulse.
2. **Overlapping pulse and encoder.** Across 27 histories the first pulse
   lasts 450 ns and can overlap position 2. Encoder highs last 50, 100 or
   200 ns. A hand-written single-SM sequence waiting on the live encoder
   misses 24 of 75 actions. The ASIC misses zero. A second PIO SM that latches
   the second edge also gives zero. This model connects a spare sticky output
   to the first SM after two clocks. The two programs are simulated separately.
   These are directed stress cases, not a population failure rate.
3. **Repeated recipe.** Preload, run, read all four states per round and
   release the slots. The eight-round variant requires 39 setup frames,
   zero live frames and 15 readout/cleanup frames versus 37, 301 and 6 for
   manual resubmission. A frame is 32 bits including CRC. Four rounds drop
   from 172 to 50 frames. Eight drop from 344 to 54, an 84.3% reduction.
   Motion pauses during manual resubmission, so this comparison measures
   traffic, not continuous throughput. Launch-position reads are optional
   and excluded on both sides. A 29-word PIO loop with an ideal DMA consumer
   also executes the eight rounds with no live CPU calls. Its 16 pulses
   are valid and it returns one branch marker per round. Those markers are
   less detailed than the ASIC history. The ASIC has no demonstrated CPU
   advantage over this fixed loop.

## SPI commands and reproduction

The submission uses policy 6 with chains and packed upload enabled. It
supports two to four rounds. The eight-round experiments above used a
separate build with BATCH_DEPTH=8. The CLI below prints frames, including a trailing response clock.
It does not transmit them. Load this recipe with the belt stopped, check
each acknowledgement and start the motion only after a successful arm.

~~~bash
python3 scripts/event_host.py step 64
python3 scripts/event_host.py task 0 1 1 1 4 0 --packed --require-ready
python3 scripts/event_host.py task 1 2 2 2 6 1 --packed --parent 0
python3 scripts/event_host.py task 2 3 2 2 8 1 --packed --parent 0 --on-failure
python3 scripts/event_host.py task 3 4 3 3 3 0 --packed --parent 1
python3 scripts/event_host.py arm 4 4
python3 scripts/event_host.py history 0
python3 scripts/event_host.py history 0 --slot 1
~~~

Only clear after all rounds are recorded, then release each slot.
The traffic test pipelines multiple commands per response flush.

| Opcode | Operation |
| --- | --- |
| 0x25 | Set nominal interval on an empty scheduler, high byte first |
| 0x26 | Read four slot states, slot 0 in the low three bits |
| 0x27 | Arm with round count in address and nonzero 8-bit stride in data |
| 0x28 | Read round by zero-based index. Active bit 20, requested bits 19–16, completed bits 15–12, four states bits 11–0 |
| 0x29 | Read launch position by round and slot. Interpret using the recorded state |
| 0x2A | Clear completed history and unlock records |

Task flag bits 3–2 select the parent, bit 4 enables the dependency and bit 5
selects failure. State 3 means complete, 4 expired, 6 conflict and 7 skipped.
The success branch waits until the parent pulse ends. A failure branch does
not wait for a peripheral acknowledgement or inspect a serial transaction.

Run from the repository root with Icarus, cocotb 2.0.1 and Python 3.11.
Install rp2040-pio-emulator==0.88.0 in the PIO_PYTHON environment.
The runner writes raw traces, test XML, comparisons and aggregates under
output/lookahead. Use EXPERIMENT_OUT to select another directory.

~~~bash
bash scripts/run_advance_experiments.sh
PDK_ROOT=/path/to/pdk MAP_OUT=output/lookahead/maps bash scripts/map_scheduler_variants.sh 3110 6110 6114 6118 8118 9118
~~~

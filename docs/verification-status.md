# Verification status

## How to review the entry

Start with the [protocol ISA](isa.md) and [host interface](event-control.md).
The central test asks whether an admitted pulse still starts at the same
encoder count when a separate serial program stalls. A simulated I²C peer
either acknowledges a probe or holds SCL low. The testbench observes the pins
and checks the trigger count, delay, pulse length and eventual GPIO release.
The host traffic test adds SPI reads across the trigger. Other RTL tests cover
overlap, chain outcomes and replay. See [the regression](../test/Makefile).

The pin tests check digital events. They cannot establish physical camera
exposure, actuator travel or timing through the board. Post-route timing
analysis checks the clock constraint, and the separate Tiny Tapeout precheck
checks the layout. The [submission checklist](submission-checklist.md)
distinguishes local results from the hosted build.

### AI assistance

OpenAI Codex helped develop the design, prepare test cases, interpret
timing and routing reports, debug the GitHub Actions flow and edit the
documentation. The evidence for each result comes from simulation,
synthesis or the physical design reports. Comparisons against a PIO model
are identified separately from hardware measurements.

## Local checkpoint before the reset changes (2026-12-15)

These figures describe the earlier local netlist. The [iteration log](design-iteration-log.md)
explains the subsequent reset changes and expanded hosted gate tests.

The submission defaults are now explicit in the top-level RTL and test flow:
20 MHz clock, width-aware lookahead arbitration (policy 6), four linked-task
rounds, packed task upload, and the 512-byte IHP SRAM program store.

- **RTL regression:** 13/13 pass with the same defaults. This includes the
  original communication and stall tests, synchronized capture, UART/I²C/SPI
  program reload, linked-task branches, four-round replay, queue/interlock
  checks, and overlapping outputs.
- **Routed gate smoke:** 4/4 pass against the depth-4 final routed netlist
  (camera timing during an I²C stall, host traffic during a stall, program
  reload, and a peripheral-facing SPI exchange). The complete routed
  no-SDF regression is not used as signoff because the available 4-state
  SRAM/clock-tree model produces X values in additional reset/status paths;
  the four-test smoke is the stable routed subset. The same `GATES=yes`
  procedure used by Tiny Tapeout `gl_test` passes locally; the remote action
  remains the final hosted authority.
- **Official precheck rule deck:** 10/10 checks pass locally against the final
  GDS, including SG13CMOS5L DRC, pin labels, boundary, layer, cell-name, and
  Verilog syntax checks. The report is retained under
  `output/submit-batch4/precheck/`.
- **FPGA fixture:** 1/1 pass for constant and variable encoder speed.
- **Full local LibreLane physical flow:** completed through GDS, LEF, DEF,
  netlist, RC extraction, LVS, and final timing checks. Detailed routing ended
  with zero routing violations; LVS reports zero errors; setup and hold
  violation counts are zero at all three checked corners.
- **Physical timing at the 50 ns (20 MHz) constraint:** worst setup slack
  +24.603 ns and worst hold slack +0.0458 ns. The final die/core area is
  1.22526/1.20817 mm² in the 8×4 wrapper; standard-cell instance area is
  362,504 µm² and the SRAM macro is 28,127 µm². Reported total power is
  3.21 mW in the configured activity model.
- **Connectivity:** VPWR and VGND IR-drop reports show connected grids, and
  the final LVS comparison matches. The local config intentionally disables
  Magic/KLayout DRC for speed; the separate official Tiny Tapeout precheck
  above is the DRC result used for submission.
- **Scheduler equivalence:** Yosys `equiv_simple` plus `equiv_induct` proves
  the current scheduler equivalent to the checked policy-6, depth-8 snapshot
  for 2,576 compare points (0 unproven). This is a structural regression
  check; the submission default remains depth 4 for the smaller physical
  candidate.

The routed artifacts are retained under `output/submit-batch4/final/` (the
generated output directory is ignored by Git). The SRAM behavioural model now
initializes simulation-only contents to zero so that gate-level reset tests do
not treat uninitialized macro read data as a design failure.

## Local experiments after the release

The [scheduler experiments](scheduler-experiments.md) record the new
20/40 MHz local layouts, 9/9 routed-netlist regression, two extra gate tests
and comparisons with stronger queue models. The default local RTL passed
7/7 including the new timing workloads. The host-ranked alternative is
mapped only. Keep the official release precheck separate from these results.

## Original release evidence

| Check | Result | What it establishes |
| --- | --- | --- |
| Pin-level RTL regression | **6/6 pass** | Task scheduling, pulse width, I²C timeout, queue handling, program reload, UART TX, and an SPI transfer with an independent simulated target |
| Gate-level regression rerun locally | **6/6 pass** | The same tests pass against both the local routed v0.2 netlist and the official routed reference netlist. |
| Host traffic + stalled I²C | **pass** | The camera pulse started inside an active host SPI status frame while I²C was stalled, lasted 200 clocks, and the protocol later timed out |
| Variable-speed fixture | **1/1 pass** | Constant and variable encoder speed both produced position 4200, two-clock delay, and 200-clock pulse |
| Host-busy comparison model | **pass** | ASIC launch bound remains fixed in the model; CPU-managed PIO delay grows with host service time |
| Yosys hierarchy/check/SCC | **pass** | No hierarchy errors, combinational loops, or `check -assert` failures. See the [public RTL, fixture and synthesis workflow](https://github.com/Chloe-2312/protocol-event-asic/actions/workflows/test.yaml) for current CI results. |
| Routed physical checkpoint | **pass for reported setup, hold, DRC and LVS** | Positive setup/hold slack at all three reported corners and zero reported routed DRC/LVS differences |
| Official Tiny Tapeout flow | **Reference GDS, 10/10 prechecks and gate-level passed** | The reference run built the same RTL and physical configuration. The [public GDS workflow](https://github.com/Chloe-2312/protocol-event-asic/actions/workflows/gds.yaml) runs the current release, including the SPI example and updated tests. |

The reference build used the 50 ns (20 MHz) clock constraint. Its
worst reported setup and hold slacks were +25.127 ns and +0.108 ns. Detailed
routing reported zero DRC errors and LVS matched. The final power-grid report
confirms that all VPWR and VGND shapes are connected after the stripe
extension and routing. The aggregate metrics also retain a diagnostic from
the earlier, pre-extension power-grid step. The flow reports zero final
slew, capacitance and fanout limit violations at the checked corners.

The direct RTL test is in [`test/test_event.py`](../test/test_event.py), the
architectural comparison is in [`scripts/compare_host_busy.py`](../scripts/compare_host_busy.py),
and the detailed evidence chain is in [`host-busy-evidence.md`](host-busy-evidence.md).

## Not yet proven

1. **Physical RP2350 comparison.** The PIO comparison is an instruction-cycle
   model plus official PIO documentation. A real board test still needs to
   measure CPU-busy intervals, FIFO/DMA service, trigger jitter, and missed
   windows with a logic analyser.
2. **Fabricated-ASIC measurement.** Pad, package,
   voltage, temperature, and board-level timing remain estimates.
3. **Additional electrical characterization.** The local report still contains fanout
   and capacitance warnings, and its IR-drop run lacks `VSRC_LOC_FILES`; these
   are not silently treated as clean signoff.

## Final claim supported now

The project can claim that the RTL scheduler and protocol engine are functionally
separated. In the acceptance workload, an admitted task generated its scheduled
output during an active host SPI transfer and a stalled I²C transaction. The
same programmable engine passed UART, I²C and peripheral-facing SPI tests
through its GPIO pins. The PIO comparison remains a model and the ASIC results are
pre-silicon.

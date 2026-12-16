# Submission checklist

**Candidate:** policy-6 lookahead, one programmable protocol engine, four
operation slots, four linked-task rounds, packed task upload, two timed output
lanes, and a 512-byte IHP SRAM program store at 20 MHz.

## How to verify a release

Use the same commit for [GDS, precheck and gate tests](https://github.com/Chloe-2312/protocol-event-asic/actions/workflows/gds.yaml)
and the [RTL and fixture tests](https://github.com/Chloe-2312/protocol-event-asic/actions/workflows/test.yaml).
Check the commit in `tt_submission/commit_id.json` before quoting
`tt_submission/stats/metrics.csv`. The hosted gate suite now includes a
four-slot overlap check alongside the four original scenarios.

## Earlier local checkpoint (15 December 2026)

- [x] RTL pin-level regression: 13/13 tests pass with the submission defaults.
- [x] FPGA fixture regression: 1/1 constant/variable-speed test passes.
- [x] Yosys hierarchy, `check -assert`, SCC, and scheduler equivalence pass.
- [x] Full local LibreLane flow reaches GDS, LEF, DEF, routed netlist, RC,
      timing, and LVS.
- [x] Routed gate smoke: 4/4 stable scenarios pass against the final depth-4
      netlist.
- [x] Official Tiny Tapeout precheck rule deck: 10/10 checks pass locally
      against the final GDS.
- [x] Tiny Tapeout `gl_test` procedure: 4/4 routed-netlist smoke tests pass
      with `GATES=yes`.
- [x] Submission artifacts are retained in `output/submit-batch4/final/`.

## Physical record for that local checkpoint

At the configured 50 ns clock constraint, the local depth-4 candidate reports
worst setup slack **+24.603 ns**, worst hold slack **+0.0458 ns**, die/core
area **1.22526/1.20817 mm²**, standard-cell instance area **362,504 µm²**,
SRAM macro area **28,127 µm²**, and vectorless total power **3.21 mW**. Final
routing and LVS report zero errors. The local LibreLane speed configuration
does not run its own Magic/KLayout DRC, but the separate official Tiny Tapeout
precheck rule deck has now passed all 10 checks.

## Scope of comparison

The PIO
comparison is still a matched architectural model, not a fabricated RP2350
measurement; its supported claim is bounded host-independent scheduling after
task admission, not universally lower raw edge latency.

# Submission checklist

**Candidate:** policy-6 lookahead, one programmable protocol engine, four
operation slots, four linked-task rounds, packed task upload, two timed output
lanes, and a 512-byte IHP SRAM program store at 20 MHz.

## Completed locally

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

## Current physical record

At the configured 50 ns clock constraint, the local depth-4 candidate reports
worst setup slack **+24.603 ns**, worst hold slack **+0.0458 ns**, die/core
area **1.22526/1.20817 mm²**, standard-cell instance area **362,504 µm²**,
SRAM macro area **28,127 µm²**, and vectorless total power **3.21 mW**. Final
routing and LVS report zero errors. The local LibreLane speed configuration
does not run its own Magic/KLayout DRC, but the separate official Tiny Tapeout
precheck rule deck has now passed all 10 checks.

## Remaining external gate

Run the repository's official Tiny Tapeout workflow. It is the authority for
the competition wrapper, precheck rule deck, and official gate-level test:

```text
.github/workflows/gds.yaml
```

No remote branch is changed by the local work in this directory. The PIO
comparison is still a matched architectural model, not a fabricated RP2350
measurement; its supported claim is bounded host-independent scheduling after
task admission, not universally lower raw edge latency.

# Verification evidence for 90c2abc

The [hardware revision](https://github.com/Chloe-2312/protocol-event-asic/tree/90c2abc4ae0d9cde516d5b256f556190b34b7789)
is the four-engine, 20 MHz design. The [original hosted build](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50506559031)
provided the artifacts below. The [repeat on main](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50527181616)
also passed GDS, precheck and gate-level tests. The full local regression used the first build's netlist.

## What to inspect

| Source | Files | Interpretation |
| --- | --- | --- |
| Tiny Tapeout submission | [Commit](commit_id.json), [PDK](pdk.json), [SHA-256](sha256.json), [compressed netlist](tt_um_chloe2312_event_control.v.gz) | The two hashes cover the original uncompressed GDS and Verilog files in `tt_submission`. The archived Verilog is sufficient for functional gate simulation with the cell and SRAM models. |
| Hosted checks | [Precheck](precheck.xml), [gate smoke](gate-smoke.xml) | 10 checks and 5 smoke cases passed. |
| Hosted GDS logs | [Metrics](metrics.csv), [final power grid](power-grid.rpt) | The post-route report confirms connectivity of both rails. The aggregate metrics retain the earlier grid check made before extension of the SRAM stripes. |
| Local simulation | [RTL](rtl-42.xml), [routed gates](gates-42.xml) | 14 suites, 42 test executions on each model. The XML groups the original cases by suite and replaces temporary paths with repository paths. The five smoke cases also exercise scenarios in the main tests. |
| Local trace comparison | [20 file hashes](traces.sha256) | Each RTL trace matched its gate counterpart and the tracked file at the listed path. Some reference files predate this hardware revision. Paths are relative to the repository root. |
| Scheduling model | [Workload replay](pio-replay.json) | Generated with [compare_timing_traces.py](../../../scripts/compare_timing_traces.py) from the verified timing trace. Model assumptions and totals are in the [comparison](../../timing-comparison.md). |

## Trace guide

| Pin-level experiment | Evidence | Trace pairs |
| --- | --- | ---: |
| Controller and receiver programs | [UART](../3551ad5/uart-trace.json), [SPI](../3551ad5/spi-trace.json), [I²C](../3551ad5/i2c-trace.json), [HX711](../3551ad5/hx711-trace.json) | 4 |
| Scheduling | [Timing](../3551ad5/timing-trace.json), [replay](../../../test/batch-trace.json), [branches](../../../test/branch-trace.json), [overlap](../../../test/overlap-trace.json) | 4 |
| Inspection and emulation | [Line, reader, scale, two SPI targets and two I²C targets](../../../examples/two_roles/README.md) | 7 |
| Concurrent engines | [Memory, gateway and recorder](../../../examples/multi_engine/evidence/multi-trace.json), [SPI shift](../../../examples/multi_engine/evidence/shift-trace.json) | 2 |
| Input phase sweeps | [Host busy](../../../examples/latency/evidence/rtl/busy.json), [other loads](../../../examples/latency/evidence/rtl/load.json), [concurrent engines](../../../examples/multi_engine/evidence/multi-latency-trace.json) | 3 |

## Independent rebuild

A fresh local build from the same RTL passed [the physical checks](../../../scripts/check_physical.py).
The netlist matched the hosted Verilog byte for byte. The GDS files differed
only in the timestamp fields of 200 BGNLIB and BGNSTR records. Zeroing those
fields in both byte streams gave SHA-256
`106645464f80a170ba1af846d752f070c25ade22f86f808b2a47907f0fcb4e60`.
Use [sha256.json](sha256.json) for the unmodified hosted files.
The precheck result above comes from GitHub. The separate local repeat
stopped while writing its report because the output directory was missing.

[Reproduction instructions](../../reproducing-verification.md) · [Physical results](../../multi-engine.md#routed-layout)

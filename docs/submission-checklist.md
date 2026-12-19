# Submission checklist

**Candidate:** hardware revision
[`3551ad5`](https://github.com/Chloe-2312/protocol-event-asic/tree/3551ad5b5b7978b1c5d178d673bdc422736d2b85).
Policy-6 lookahead, one programmable protocol engine, four operation slots,
four linked-task rounds, packed task upload, two timed output lanes, and a
512-byte IHP SRAM program store at 20 MHz.

The four-engine design in this folder is newer and not yet ready to replace this
candidate. See its [results and open steps](multi-engine.md#not-done-yet).

## Entry contents

- [x] RTL in [`src`](../src) and tests in [`test`](../test)
- [x] [GDS, precheck and gate tests](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49738750153) pass
- [x] [RTL, fixture and synthesis checks](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49738750184) pass
- [x] [17 RTL tests](evidence/3551ad5/rtl-17.xml) and the same tests on the routed netlist in two groups ([14 prior](evidence/3551ad5/gates-full.xml), [3 new](evidence/3551ad5/gates-protocols.xml))
- [x] [UART RX, SPI modes 0–3, I²C register reads and writes](../examples/protocols/README.md) with 45 pin scenarios
- [x] [Post-layout HX711 program](../examples/hx711/README.md) tested on RTL and the frozen routed netlist
- [x] [GitHub verification](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/49867944681) reproduced the HX711 trace on both models and passed the original test workflow
- [x] [Reproduction commands, pinned models and gate evidence](reproducing-verification.md)
- [x] [Architecture and host interface](event-control.md) and [instruction set](isa.md)
- [x] Assembler and [protocol examples](../firmware/README.md)
- [x] [Verification write-up](verification-status.md), including AI assistance
- [ ] Contest entry form

The [competition page](https://www.tinytapeout.com/competitions/jane-street-tt-protocol-emulator/)
gives a deadline of 18 January 2027 and says the form will be added closer to
that date.

## Before submitting

1. If `src`, `test`, `firmware` or `info.yaml` has changed since `3551ad5`,
   wait for new [GDS](https://github.com/Chloe-2312/protocol-event-asic/actions/workflows/gds.yaml)
   and [test](https://github.com/Chloe-2312/protocol-event-asic/actions/workflows/test.yaml)
   runs, then update the verification record.
2. The programs in `examples/hx711` and `examples/protocols` use the
   existing netlist. They run in the test workflow without rebuilding GDS.
   If a new layout is made, update the archived netlist and hashes before
   claiming that the release runner covers that layout.
3. Match `tt_submission/commit_id.json` to the revision being quoted before
   using figures from `tt_submission/stats/metrics.csv`.

## Earlier candidate

The local layout of 15 December is superseded. Its figures remain in the
[iteration log](design-iteration-log.md#submission-candidate-policy-6-lookahead-with-bounded-chains-and-replay).

# Submission checklist

**Candidate** [`90c2abc`](https://github.com/Chloe-2312/protocol-event-asic/tree/90c2abc4ae0d9cde516d5b256f556190b34b7789). Four programmable protocol engines, independent event control, a pin recorder and ten SRAM macros. IHP CMOS5L, 8 × 4 tiles, 20 MHz.

- [x] Public repository with [RTL](../src) and [tests](../test)
- [x] [Passing GDS, precheck and gate-level tests for the candidate](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50506559031)
- [x] [Architecture and host commands](multi-engine.md), [event scheduler](event-control.md), [instruction set](isa.md) and [assembler](../firmware/README.md)
- [x] [UART, SPI and I²C](../examples/protocols/README.md), [HX711](../examples/hx711/README.md), [controller and device emulation examples](../examples/two_roles/README.md) and [concurrent engines](../examples/multi_engine/README.md)
- [x] [Verification write-up](verification-status.md) and [four-engine physical results](multi-engine.md#routed-layout)
- [x] [Full RTL and gate regression](evidence/90c2abc/README.md) with the hosted netlist, 42 executions per model and 20 matching trace pairs
- [x] [Reproduction commands](reproducing-verification.md) and [AI disclosure](verification-status.md#ai-assistance)
- [x] [Repeat build on main](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50527181616) passed GDS, precheck and gate smoke
- [ ] Review the final competition write-up against the four-engine candidate and its evidence
- [ ] Submit the public repository link through the competition entry form

The [competition page](https://www.tinytapeout.com/competitions/jane-street-tt-protocol-emulator/) lists 18 January 2027 as the deadline and says the entry form will be added closer to that date. A demo is optional. If included, show a reload with the HX711 program first, followed by device emulation or the concurrent gateway and scheduled output. Point viewers to the simulation commands and identify any figures from the earlier revision.

Use the `tt_submission` artifact from the linked passing run. Check [commit_id.json](evidence/90c2abc/commit_id.json) and [SHA-256 hashes](evidence/90c2abc/sha256.json) against that download. The [rebuild record](evidence/90c2abc/README.md#independent-rebuild) compares the layout and netlist with an independent local build. Documentation commits do not change the hardware SHA. If RTL or physical inputs change, verify the new build and update all artifact references before submission.

The single-engine [`3551ad5` verification record](verification-status.md#single-engine-reference) remains available for the earlier scheduler and protocol experiments.

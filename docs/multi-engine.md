# Four protocol engines, data memory, shift hardware and a pin recorder

Hardware 90c2abc extends the single-engine design 3551ad5. The scheduler and the host SPI port are
unchanged. After reset, engine 0 is selected and owns every pin, so host
software and programs for the earlier chip work without changes.

| Addition | What it does |
| --- | --- |
| Four engines | Each has its own 256-word program memory, registers, run limit and status |
| Data memory | 512 bytes per engine, shared with the host while the program runs |
| Mailboxes | One byte for every ordered pair of engines |
| Shift instruction | One byte per SFT instruction, as SPI controller or target, in four modes and either bit order |
| Pin recorder | The last or first 256 changes of 12 signals, with 50 ns resolution |

`ENGINES` (1 to 4) and `RECORDER` (0 or 1) are parameters of the top module.

## Host commands

Commands 0x10 to 0x17 act on the selected engine. Uploads to different
engines can be interleaved with each other and with task commands.

| Command | Address and data | Result |
| --- | --- | --- |
| 0x18 Select engine | Engine 0 to 3, zero | Later engine commands use it |
| 0x19 Map pins | Rotation 0 to 7, pin mask | Claim these pins. Program pin p becomes package pin (p + rotation) mod 8. Rejected if another engine owns one of them or this engine is running |
| 0x1A, 0x1B Write data | Address, byte | Write bank 0 or 1. Allowed while the program runs |
| 0x1C, 0x1D Read data | Address, zero | 0xD0 or 0xD1, address, zero, byte. BUSY means read again |
| 0x1E Engine summary | 0 or 1, zero | 0: selected engine in bits 17:16 and four status fields, engine n in bits 4n+2:4n. 1: the four pin masks |
| 0x50 Record mask | Bits 11:8, bits 7:0 | Signals that create an entry. UIO 7:0, camera, reject, encoder, ready |
| 0x51 Start recording | Zero, options | Bit 0: keep the latest 256 entries instead of the first. Bit 1: stop when a program faults or times out |
| 0x52 Stop recording | Both zero | |
| 0x53 Recorder status | Both zero | Running bit 31, stopped by a failure bit 30, entries bits 16:8, next address bits 7:0 |
| 0x54 Read entry | Address, zero | Time in clocks bits 31:12, signals bits 11:0. Only while stopped |

All engines can read all eight pins. Only the owner can drive one.
The open-drain mask (0x17) uses package pin numbers and is kept per engine.
`scripts/multi_host.py` builds these frames and decodes a recording.

UO3 is engine 0 busy, as before. UO5 to UO7 are engines 1 to 3 busy.

## Why the trigger latency does not change

The trigger path runs from the encoder input through the synchronizer and the
scheduler to the output pin. A trace of the synthesized logic finds 812
register bits that can influence the two trigger outputs. None belongs to an
engine, a mailbox or the recorder, and no protocol pin is among the inputs.

At 20 MHz, the [475 phase-sweep observations](verification-status.md#trigger-timing)
cover host stalls, a blocked I²C peer, concurrent programs and recorder
activity. For accepted tasks with no arbitration delay and a free output,
the pulse started two clocks after the first qualifying sample. The
input-edge-to-pulse interval was 101–149 ns in functional simulation.

## Four-engine regression

The [full regression](evidence/90c2abc/README.md) passed 42 test executions
on RTL and 42 on the hosted netlist. All 20 pin traces matched exactly.
The [reproduction guide](reproducing-verification.md) uses the archived
netlist so that rerunning the tests does not require another layout build.

With SFT, a 26-word program serves a 256-byte SPI memory at 2.5 MHz in all four
modes, over ten clock phases. At 3.3 MHz it fails. The earlier target program
used 234 to 239 words for two bytes and reached 1 MHz. As a controller, SFT
passes from 38.8 kHz to 3.3 MHz. Two engines on one chip also exchange data as
controller and target on shared wires, at up to 2.5 MHz.

See [examples/multi_engine](../examples/multi_engine/README.md) for the tests.

## Architecture exploration before routing

The following estimates compare design options before physical repair.
For final area and timing use the [routed results](#routed-layout).

| Configuration | Mapped cells (µm²) | SRAM macros | Flip-flops |
| --- | --- | --- | --- |
| Hardware 3551ad5 | 204,092 | 1 | 1,877 |
| Two engines, recorder | 239,070 | 6 | 2,179 |
| Four engines, no recorder | 283,521 | 8 | 2,527 |
| Four engines, recorder | 291,657 | 10 | 2,617 |
| Four engines, recorder, SFT (this design) | 298,047 | 10 | 2,689 |

A local placement and global routing run used the Tiny Tapeout 8x4 template
and the IHP cells, without power stripes, antenna repair or detailed routing.
The same script ran on the earlier chip as a reference.

| Local run | Earlier chip | This design |
| --- | --- | --- |
| Cells and macros / core area | 25.3% | 57.1% |
| Routing overflow | 0 | 0 |
| Routing resources used | 9.2% | 22.4% |
| Setup slack, slow corner | 33.7 ns | 30.4 ns |

The official flow reported 34.4% for the earlier chip, because it inserts more
buffers. The projected 66–70% range for the four-engine design is consistent with the final 69.54%.

## Why there are still four task slots

Widening the scheduler to eight slots raises its mapped area from 145,537 to
279,316 µm². That would bring the chip to roughly 81 to 92% utilization and
change the circuit that sets the trigger latency. The eight-slot version was
only synthesized to measure its area. It is not part of this design.

## Routed layout

The four-engine candidate [`90c2abc`](https://github.com/Chloe-2312/protocol-event-asic/tree/90c2abc4ae0d9cde516d5b256f556190b34b7789) was built from source by the [Tiny Tapeout workflow](https://github.com/Chloe-2312/protocol-event-asic/actions/runs/50506559031) using IHP CMOS5L, the 8 × 4 template and a 20 MHz design clock. The same run passed GDS, precheck and the hosted gate-level tests. Download the `tt_submission` artifact from that run. The [commit record](evidence/90c2abc/commit_id.json) and [file hashes](evidence/90c2abc/sha256.json) identify the build and its files.

| Check | Result |
| --- | --- |
| Routing DRC, LVS and antenna violations | 0 |
| Maximum transition, capacitance and fanout violations | 0 across three timing corners |
| Worst setup slack, fast / typical / slow | 33.944 / 30.904 / 22.679 ns |
| Worst hold slack, fast / typical / slow | 0.331 / 0.644 / 1.169 ns |
| VPWR and VGND post-route connectivity | [All shapes connected](evidence/90c2abc/power-grid.rpt) |
| Tiny Tapeout precheck | [10/10](evidence/90c2abc/precheck.xml) |
| Hosted gate-level smoke tests | [5/5](evidence/90c2abc/gate-smoke.xml) |
| Standard cells / SRAM area | 558,913 / 281,271 µm² |
| Die / core area | 1.22526 / 1.20817 mm² |
| Core utilization | 69.54% |
| SRAM macros | 10 |
| Estimated power, typical corner | 5.18 mW |

See [extracted metrics](evidence/90c2abc/metrics.csv) and [physical-flow instructions](../flow/README.md). The physical flow applies placement-specific routing constraints before detailed routing. The build creates a fresh layout from RTL and independently checks the resulting GDS and netlist. Extracted timing and power are tool estimates. Trigger-latency numbers come from pin-level simulation.

### SRAM supply and antenna fixes

An earlier placement lacked a nearby standard-cell VPWR rail for the SRAM array supplies. Moving the SRAMs 18.9 µm inward and extending their power stripes resolved the supply connectivity check. Routing constraints through the area beside the recorder SRAM, short local antenna repairs and load splitting helped the router close the layout. The final automatic split is applied if an added diode would take a driver past its fanout limit.

The aggregate metrics retain 580 power-grid markers from the earlier check before the SRAM stripes were extended. The final [OpenROAD report](evidence/90c2abc/power-grid.rpt) confirms connectivity on VPWR and VGND. The [physical checker](../scripts/check_physical.py) requires both confirmations.

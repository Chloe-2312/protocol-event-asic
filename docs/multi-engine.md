# Four protocol engines, data memory, shift hardware and a pin recorder

This branch extends hardware 3551ad5. The scheduler and the host SPI port are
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

The pin-level measurement agrees. With four programs running, the recorder on
and the host busy, 175 triggers over seven conditions start 101 to 149 ns after
the input edge. That is the range measured with one engine.

## Results so far

All 17 earlier tests, the seven two-chip examples and the 300-trigger latency
sweep pass on this RTL. The archived two-chip and latency traces are reproduced
byte for byte. The seven functional tests, three shift tests and seven latency
conditions pass on this RTL. All of them also pass on the [routed
netlist](#routed-layout) with identical traces.

With SFT, a 26-word program serves a 256-byte SPI memory at 2.5 MHz in all four
modes, over ten clock phases. At 3.3 MHz it fails. The earlier target program
used 234 to 239 words for two bytes and reached 1 MHz. As a controller, SFT
passes from 38.8 kHz to 3.3 MHz. Two engines on one chip also exchange data as
controller and target on shared wires, at up to 2.5 MHz.

See [examples/multi_engine](../examples/multi_engine/README.md) for the tests.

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
buffers. Scaling by that difference puts this design at about 66 to 70%.

## Why there are still four task slots

Widening the scheduler to eight slots raises its mapped area from 145,537 to
279,316 µm². That would bring the chip to roughly 81 to 92% utilization and
change the circuit that sets the trigger latency. The eight-slot version was
only synthesized to measure its area. It is not part of this design.

## Routed layout

The routed layout for this design was built locally on 19 December 2026
with LibreLane 3.1.0.dev8. It is not a GitHub or Tiny Tapeout artifact and has
no commit yet. Its [metrics](evidence/multi-engine/metrics.csv),
[netlist](evidence/multi-engine/tt_um_chloe2312_event_control.v.gz),
[precheck report](evidence/multi-engine/precheck.md),
[gate results](evidence/multi-engine/gates.json) and
[file hashes](evidence/multi-engine/build.json) are archived.

| Check | Result |
| --- | --- |
| Routing design-rule errors | 0 |
| LVS errors | 0 |
| Setup and hold violations, three corners | 0 |
| Worst setup slack, fast / typical / slow | 33.946 / 30.908 / 22.627 ns |
| Worst hold slack, fast / typical / slow | 0.335 / 0.639 / 1.164 ns |
| VPWR and VGND connectivity after routing | All shapes connected |
| Local Tiny Tapeout precheck | 10/10 |
| Standard cells / SRAM area | 558,690 / 281,271 µm² |
| Core utilization | 69.5% |
| Estimated power, typical corner | 5.16 mW |
| Antenna violations | 0 |
| Maximum capacitance violations | 0 |
| **Maximum slew violations, fast / typical / slow** | **0 / 0 / 2** |
| **Fanout violations** | **5** |

The two slew violations are the two ends of one net, 8% over the limit in the
slow corner. Four of the five fanout violations are clock buffers. Antenna
diodes count as loads there. All five outputs meet their slew and capacitance
limits.

All tests pass on this netlist: the 17 release tests, the five hosted smoke
tests, the seven paper demos, 300 latency triggers, seven multi-engine tests,
three shift tests and 175 latency triggers with several programs. Every trace
matches the RTL trace byte for byte.

### SRAM supply fault

The earlier macro positions left every SRAM cell array without power. The SRAM
has separate supplies for its array and its periphery, and the array supply
needs a standard-cell VPWR rail beside it. At the edge of the core there was
none. Timing, DRC and routing did not report this. The post-route connectivity
check did. The macros now sit 18.9 µm further in.

### Antenna repair

After the first clean route, 124 nets needed antenna diodes. The standard repair
also rewrites route plans, and rerouting stalled in the crowded area beside one
recorder SRAM. `flow/route_antennas.tcl` keeps the original plan of each repaired
net and adds a short link to its diode. Two nets still failed, because a long
Metal2 wire reached the gate before its diodes connected. Those wires moved to
Metal4.

## Not done yet

- The bold rows above.
- One uninterrupted build from source. The layout was built in stages. From
  synthesis to detailed routing, a build from the repository files gives the
  same netlist and placement. From the first clean route to the final layout,
  the repository's antenna repair step was run. The first detailed route in
  between took several hours and has not been repeated with the final files.
- The official GDS flow, precheck and gate test on GitHub. That workflow uses
  LibreLane 3.1.0rc1, not the local version, and stops after 100 minutes. Local
  routing took several hours, so the time limit must be raised. Its path filter
  also needs `flow/**` and `librelane_plugin_repair.py`.

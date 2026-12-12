# Verification status

Updated: 2026-12-12

## Completed in the current checkout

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

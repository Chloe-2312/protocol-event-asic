# Four-engine physical constraints

The 8 × 4 layout uses ten SRAMs. Rebuilding starts at the RTL in
`info.yaml`. The placement is deterministic with the pinned Linux ARM64
LibreLane image, IHP revision and thread count in `scripts/harden_four.sh`
and `src/config.json`. See the GDS workflow for Tiny Tapeout tooling.

After global routing the plugin checks the complete placed DEF fingerprint.
A changed placement stops the build. These physical inputs are specific to
this design and must be regenerated if synthesis or placement changes.

* `diode_placement.txt` lists 132 extra diode locations from the two repair
  passes of the previous local layout, power5-f.
* `corridors.def.gz` contains wire paths on 9,012 nets from that layout,
  including long nets, clock branches and the congested recorder corridor.
  They are starting routes for the detailed router. They contain no cells,
  logic connections, placement database, gate netlist or signoff results.
* `split_loads.tcl` places six non-inverting buffers on the freshly built
  design and reconnects selected loads. Clock leaf 84 drives its nearby
  group through a buffer to avoid a long unprotected input wire.
* `clock_crossing.def` guides two clock branches. A short Metal4 section
  carries leaf 84 over leaf 161 on Metal3 at x = 1072.38 µm.

All other signals are routed by OpenROAD. Its antenna loop handles remaining
violations. A repair diode counts as a load. Where it takes a driver past its
limit of eight, `route_antennas.tcl` adds a buffer that takes over the four
loads farthest from the driver. Early power-grid analysis runs before the custom SRAM power
stripes have been extended. The final grid report must show both rails
connected. `scripts/check_physical.py` also requires zero DRC, LVS, antenna,
transition, capacitance and fanout errors and nonnegative setup and hold.
The separate Tiny Tapeout precheck runs the process DRC on the GDS.

For a fresh functional comparison, run under Icarus 13 and cocotb 2.0.1:

```sh
python3 scripts/four_regression.py --output output/check
python3 scripts/four_regression.py --output output/check --pdk .cache/pdk \
  --netlist runs/wokwi/final/nl/tt_um_chloe2312_event_control.nl.v
```

Use a new output directory for each pair. The second run compares test names
and actual trace files with the first. Gate simulation has zero cell delay.
Use extracted STA for timing.

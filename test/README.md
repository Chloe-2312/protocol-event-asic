# Event-control simulation

Run `bash scripts/test-local.sh` from the repository root with Icarus Verilog
and uv available. The default build tests the active Tiny Tapeout top using
host SPI, part and encoder inputs, and the actual output pins. The testbench
uses a simulated 20 MHz clock.

The tests compare camera timing under normal and stalled communication and
cover queue saturation, status retention, output conflicts, independent and
overlapping pulses, arrival capture, and protocol reload. Pin-level checks
verify UART, I²C and peripheral-facing SPI independently of the host port.
The same tests can run against an official Tiny Tapeout gate netlist via
`GATES=yes` when the gate netlist and PDK models are available.

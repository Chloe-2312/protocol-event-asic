# Trigger latency under host load

The [four-engine regression](../../docs/verification-status.md#four-engine-submission-candidate)
also verified this example on `90c2abc` RTL and routed gates. The original
single-engine experiment is documented below.

How long does an accepted task take to fire, and does a busy host change it?
This test uses hardware revision 3551ad5 unchanged. It is separate from the
17 release tests.

Each trigger edge is applied between clock edges, and the delay is measured
from the input pin to the output pin. The tasks are accepted beforehand and
their output is free. Twelve conditions with 25 trigger times each give 300
triggers.

| Group | Conditions |
| --- | --- |
| `busy` | The host polls status, then stops in the middle of a transfer for 0, 0.25, 0.5, 1, 1.5 or 2 µs, starting at the trigger |
| `load` | Host silent, corrupted frames, another task committed near the trigger, I²C stalled with polling, and ready as the trigger with and without polling |

**Result:** 101 to 149 ns in every condition at 20 MHz. The output always
changes two clocks after the trigger is sampled. RTL and the routed netlist
give identical traces.

`test/test_event_clock.py` already swept the encoder phase with an idle host
on an earlier design candidate. This test adds host load, a stalled protocol
engine and the ready input on the frozen revision.

```sh
bash examples/latency/run.sh rtl      # about 3 minutes
bash examples/latency/run.sh gates    # about 40 minutes, Icarus 13.0
```

Put cocotb 2.0.1 and Icarus Verilog on `PATH`. Gate runs use the IHP
models cached by `python3 scripts/verify_release.py gates --suite hx711 --fetch-models`.
To use another location, set `PDK` to the directory containing
`sg13cmos5l_udp.v` and `sg13cmos5l_stdcell.v`. Both modes compare their
results with the two archived traces for each group.

Limits: digital simulation without back-annotated delay, pad or board delay,
or synchronizer metastability. If tasks compete for one output, the wait for
that output adds to the latency.

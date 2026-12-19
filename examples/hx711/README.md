# Adding a weighing station after layout

The [four-engine regression](../../docs/verification-status.md#four-engine-submission-candidate)
also verified this example on `90c2abc` RTL and routed gates. The original
single-engine experiment is documented below.

An equipment builder wants to add a load cell to an inspection machine. The
existing camera still needs its trigger when the carton reaches the inspection
point. Can the board read a new type of sensor without changing the chip or
waiting for the sensor before triggering the camera?

We chose the HX711 **after** routing [hardware revision 3551ad5](https://github.com/Chloe-2312/protocol-event-asic/tree/3551ad5b5b7978b1c5d178d673bdc422736d2b85).
Its two-wire digital interface uses the number of clock pulses to select the
next conversion. The test first decodes a UART byte (0xA5), then uploads
[109 instructions](hx711.asm) over host SPI without resetting the chip. The
assembly uses 218 of 512 program bytes. The RTL, assembler, instruction set,
scheduler and routed netlist are unchanged.

## Interface

The [HX711 datasheet, pp. 4–5](https://cdn.sparkfun.com/datasheets/Sensors/ForceFlex/hx711_english.pdf#page=4)
defines the bit order, timing and conversion selection. Connect DOUT to UIO0
(input) and PD_SCK to UIO4 (push-pull output). Keep PD_SCK low while the chip
releases its pins, for example with a pull-down. The model assumes compatible
logic levels. It simulates the converter's digital pins only.

1. Generate the SPI upload frames from the repository root.
   ```sh
   python3 scripts/event_host.py program examples/hx711/hx711.asm
   ```
2. Send the frames over the [host port](../../docs/event-control.md#host-spi).
   Clear the open-drain mask with command `0x17`. Set the execution budget
   with `0x15`, then start at word zero with `0x14`.
3. The program waits for DOUT to go low, then shifts in 24 bits, most
   significant bit first. The first two bytes use loops. The last byte is
   unrolled so R2 can hold data after serving as the loop counter.
4. Read `0x16` at addresses 0, 1 and 2. Only use data with status 2
   (complete). Concatenate the low bytes as R0:R1:R2 and sign-extend the
   24-bit two's-complement value. Status 4 indicates a timeout.
5. The last `MOVI R3, 1` selects one extra pulse. Setting that immediate to
   2 or 3 and reloading selects a different mode for the **next** conversion.
   The test exercises all three images on the same hardware.

## Pin-level acceptance test

The [testbench](test_hx711.py) drives data from observed clock edges. It
delays each bit by 100 ns and checks the first rising edge is at least 100 ns
after readiness. It checks high times of 0.2–50 µs, low intervals of at least
0.2 µs, pulse count, returned bytes and pin release. No data clock is allowed
before readiness. At 20 MHz the observed high times were 450–500 ns and the
low intervals between pulses were 250–450 ns.

| Raw sample | DOUT ready after (clocks) | PD_SCK pulses | Next mode | Camera delay (clocks) |
| --- | ---: | ---: | --- | ---: |
| 0x123456 | 0 | 25 | A × 128 | — |
| 0x800000 | 800 | 25 | A × 128 | 2 |
| 0xFFFFFF | 19 | 25 | A × 128 | — |
| No sample | Never | 0 | Timeout | 2 |
| 0x000000 | 800 | 25 | A × 128 | 2 |
| 0x7FFFFF | 0 | 26 | B × 32 | — |
| 0xA55A81 | 800 | 27 | A × 64 | 2 |

A dash means no camera action was submitted. All four scheduled actions
produced one 20-clock pulse on output 0, two clocks after the target encoder
edge, while the protocol engine was busy. Output 1 remained inactive. The
unresponsive case timed out after 2,048 clocks and released the pins. The next
read succeeded without reset. The [recorded trace](../../docs/evidence/3551ad5/hx711-trace.json)
matches on RTL and the routed functional model.

**Timing scope.** The accelerated test uses a 102.4 µs timeout. A real
converter typically runs at 10 or 80 samples/s, so a host starting before the
next conversion must budget for conversion time, settling and readout. Even
the default 1 ms budget can be too short. This program reads one ready
sample, with a bounded wait. It does not test analogue accuracy, continuous
sampling, electrical compatibility or a physical camera. Only a successful
transaction may be used as a reading.

[Reproduce the test and the full gate regression](../../docs/reproducing-verification.md)

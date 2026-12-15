# Host-busy timing evidence

This note separates direct evidence from the architectural claim being tested.
It does not claim that the ASIC has lower raw edge latency than every PIO
configuration.

## Evidence from the PIO platform

- RP2350 PIO state machines execute short programs independently, but data is
  exchanged through finite TX/RX FIFOs and a DMA interface. The official API
  documents four 32-bit words in each direction, with an optional FIFO join.
  See the [Raspberry Pi PIO API](https://www.raspberrypi.com/documentation/pico-sdk/hardware.html).
- A PIO `WAIT` instruction stalls until its condition is met. A FIFO read or
  write can also stall when the corresponding FIFO is empty or full. See the
  [PIO instruction reference](https://datasheets.raspberrypi.com/pico/sdk/pico_c_sdk.pdf#page=69)
  and the [RP2350 datasheet](https://datasheets.raspberrypi.com/rp2350/rp2350-datasheet.pdf).
- The official UART example uses a PIO interrupt to drain received characters
  into a software queue. The official DMA example uses a processor interrupt
  handler to reconfigure and restart a DMA channel after a block completes:
  [PIO UART interrupt example](https://github.com/raspberrypi/pico-examples/blob/master/pio/uart_rx/uart_rx_intr.c),
  [DMA channel IRQ example](https://github.com/raspberrypi/pico-examples/blob/master/dma/channel_irq/channel_irq.c).
- The Cortex-M33 interrupt path is designed to be fast, but it is still an
  exception path whose response depends on the current processor state and
  interrupt priority. Arm documents automatic stacking, prioritisation, and
  extra wake-up latency for deep sleep in the [Cortex-M33 generic guide](https://documentation-service.arm.com/static/63e653688e13d11599a91c2a#page=75).
  Arm's interrupt-latency guide also distinguishes entry latency from the
  software work performed by the handler and notes that current execution and
  nested interrupts affect the response interval: [Arm interrupt-latency guide](https://developer.arm.com/community/arm-community-blogs/b/architectures-and-processors-blog/posts/beginner-guide-on-interrupt-latency-and-interrupt-latency-of-the-arm-cortex-m-processors).

These facts support a conditional statement: a CPU-managed PIO operation has
an additional service path (interrupt, FIFO/DMA service, or descriptor
re-arm), whereas a fully pre-armed PIO operation does not.

## Evidence from this ASIC

The local RTL and gate-level acceptance workload passes the same camera pulse
test with normal I²C and with the I²C clock held low. In both cases the camera
output starts two chip clocks after the target encoder edge, holds for the
configured width, and the stalled protocol engine eventually times out. The
test is defined in [`event-control.md`](event-control.md).

This directly supports the narrower claim that, after a task is admitted, a
protocol-engine wait does not delay the independent scheduled output.

The RTL regression now adds `scheduled_output_survives_host_traffic_while_i2c_stalls`.
After the task is submitted and the I²C probe is deliberately stalled, the
test advances the encoder during a host-SPI status frame, then issues eight
more status reads. Exactly one camera pulse starts before the active frame
ends. Its width is 200 clocks, no reject pulse is produced, and the protocol
later reports a timeout.

## Host-busy comparison model

[`scripts/compare_host_busy.py`](../scripts/compare_host_busy.py) models a
five-clock output window with the task admitted before the host-busy interval.
The ASIC launch cost is two clocks. The pre-armed PIO reference is one clock.
The CPU-managed PIO reference adds a configurable host-service cost.

With a four-clock service cost, the CPU-managed path misses the five-clock
window once the host is busy for two or more clocks; the ASIC remains at two
clocks. Sweeping the service cost from one to eight clocks shows the same
trend: ASIC tolerance stays at three busy clocks, while CPU-managed PIO
tolerance falls from four to zero.

This is an architectural model, not an RP2350 board measurement. The final
hardware comparison must run the same workload on an RP2350 and measure
edge-to-output latency, jitter, missed windows, and CPU service cycles.

The [matched timing workloads](timing-comparison.md) replay measured ASIC
pin traces and cover conditional reordering, two outputs, and fault cases.

## Claim that is justified now

> The ASIC is not necessarily faster than a fully pre-armed PIO. Its potential
> advantage is a bounded trigger path after task admission: host CPU load and a
> stalled protocol transaction do not add service time to the scheduled output.


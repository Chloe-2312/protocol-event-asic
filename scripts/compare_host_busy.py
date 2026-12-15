#!/usr/bin/env python3
"""Compare event timing when the host is busy.

This is an architectural workload model, not a post-silicon timing claim.
Both designs receive the task before the host-busy interval.  The ASIC has a
local task record and observes the event directly.  The CPU-managed PIO
baseline must service the event and enqueue the output after the CPU becomes
available.  A second PIO row models the best case in which the PIO action was
fully pre-armed before the event.

Run from the repository root:
    python3 scripts/compare_host_busy.py
"""

from __future__ import annotations

import json
from pathlib import Path


EVENT = 100
WINDOW = 5
ASIC_LAUNCH = 2
PIO_PREARMED = 1
PIO_SERVICE = 4
PIO_SERVICE_COSTS = (1, 2, 4, 8)
BUSY_LENGTHS = (0, 1, 2, 4, 8, 16, 32)


def record(busy_cycles: int) -> dict[str, int | bool]:
    """Return trigger delay and deadline result for one host-busy interval."""

    # The ASIC task is admitted before the busy interval.  After admission,
    # the event path does not use an interrupt, FIFO refill, or DMA re-arm.
    asic_delay = ASIC_LAUNCH

    # Best-case PIO: WAIT/SET is already loaded and its FIFO/DMA stream is
    # fed.  Host load therefore does not affect this row.
    pio_prearmed_delay = PIO_PREARMED

    # CPU-managed PIO: the event handler can run only after the host busy
    # interval.  It then needs PIO service cycles to enqueue the action.
    pio_cpu_delay = busy_cycles + PIO_SERVICE

    return {
        "busy_cycles": busy_cycles,
        "asic_delay": asic_delay,
        "asic_meets_window": asic_delay <= WINDOW,
        "pio_prearmed_delay": pio_prearmed_delay,
        "pio_prearmed_meets_window": pio_prearmed_delay <= WINDOW,
        "pio_cpu_managed_delay": pio_cpu_delay,
        "pio_cpu_managed_meets_window": pio_cpu_delay <= WINDOW,
        "asic_host_service_cycles": 0,
        "pio_prearmed_host_service_cycles": 0,
        "pio_cpu_managed_host_service_cycles": PIO_SERVICE,
    }


def service_sweep() -> list[dict[str, int]]:
    """Show how the result changes with the PIO host-service cost."""

    rows: list[dict[str, int]] = []
    for service_cycles in PIO_SERVICE_COSTS:
        pio_max_busy = max(
            (busy for busy in range(WINDOW + 1)
             if busy + service_cycles <= WINDOW),
            default=-1,
        )
        rows.append(
            {
                "pio_service_cycles": service_cycles,
                "asic_launch_slack_cycles": WINDOW - ASIC_LAUNCH,
                "pio_cpu_max_busy_cycles": pio_max_busy,
            }
        )
    return rows


def main() -> None:
    rows = [record(length) for length in BUSY_LENGTHS]
    sweep = service_sweep()
    out = Path("output/host-busy-comparison.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "model": {
                    "event_cycle": EVENT,
                    "window_cycles": WINDOW,
                    "asic_launch_cycles": ASIC_LAUNCH,
                    "pio_prearmed_cycles": PIO_PREARMED,
                    "pio_cpu_service_cycles": PIO_SERVICE,
                    "task_admitted_before_host_busy": True,
                },
                "rows": rows,
                "service_sweep": sweep,
            },
            indent=2,
        )
        + "\n"
    )

    print("host_busy_cycles,asic_delay,asic_ok,pio_prearmed_delay,pio_prearmed_ok,pio_cpu_delay,pio_cpu_ok")
    for row in rows:
        print(
            f"{row['busy_cycles']},{row['asic_delay']},{int(row['asic_meets_window'])},"
            f"{row['pio_prearmed_delay']},{int(row['pio_prearmed_meets_window'])},"
            f"{row['pio_cpu_managed_delay']},{int(row['pio_cpu_managed_meets_window'])}"
        )
    print("\nPIO service cost sweep (five-clock output window)")
    print("pio_service_cycles,asic_launch_slack_cycles,pio_cpu_max_busy_cycles")
    for row in sweep:
        print(
            f"{row['pio_service_cycles']},{row['asic_launch_slack_cycles']},"
            f"{row['pio_cpu_max_busy_cycles']}"
        )
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()

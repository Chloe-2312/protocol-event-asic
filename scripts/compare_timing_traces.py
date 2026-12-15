#!/usr/bin/env python3
"""Replay measured ASIC pin stimulus against explicitly bounded PIO models."""

import argparse
from bisect import bisect_right
import json
from pathlib import Path


TICKS_PER_NS = 6
SHORTEST_TIMING_WINDOW_NS = 250
COMPLETE = 3


def latency_for_ready_pulse(case, task_index, launch_ns):
    task = case["tasks"][task_index]
    eligible_ns = case["encoder_ns"][task["target"] - 1]
    if task["ready"] and case["ready_ns"] is not None:
        eligible_ns = max(eligible_ns, case["ready_ns"])
    return launch_ns - eligible_ns


def score(case, launches):
    if len(case["tasks"]) != len(launches):
        raise ValueError("trace must contain one result for each task")
    on_time = misses = unexpected = 0
    delays = []
    for index, (task, launch) in enumerate(zip(case["tasks"], launches)):
        expected = task["expected"] == COMPLETE
        if launch is None:
            misses += int(expected)
            continue
        position = bisect_right(case["encoder_ns"], launch)
        ready = not task["ready"] or case["ready_ns"] is not None and launch >= case["ready_ns"]
        legal = ready and task["target"] <= position <= task["latest"]
        if not expected or not legal:
            unexpected += 1
            misses += int(expected)
            continue
        on_time += 1
        delays.append(latency_for_ready_pulse(case, index, launch))
    return dict(on_time=on_time, misses=misses, unexpected=unexpected,
                max_latency_ns=max(delays, default=None),
                over_250_ns=sum(delay > SHORTEST_TIMING_WINDOW_NS for delay in delays))


def pio_replay(case, mhz, phase, strategy, *, cpu_busy_ns=0, cpu_service_ns=0):
    """Use ideal DMA preload, stable clocks, and no pad or memory-bus delay.

    Each lane can start one pulse at a time. A two-cycle input synchronizer
    precedes one cycle of output dispatch. Full-lookahead gives the PIO model
    arbitrary descriptor selection in one clock. CPU dispatch waits for CPU
    availability and assumed service but gives it parallel descriptor handling.
    """
    period = 6000 // mhz
    encoder = [time * TICKS_PER_NS for time in case["encoder_ns"]]
    ready = case["ready_ns"]
    ready_tick = None if ready is None else ready * TICKS_PER_NS
    blackout_start = encoder[0]
    blackout_end = blackout_start + cpu_busy_ns * TICKS_PER_NS
    tasks = case["tasks"]
    waiting = set(range(len(tasks)))
    launches = [None] * len(tasks)
    release = [0, 0]
    service_done = {}

    for tick in range(phase, case["end_ns"] * TICKS_PER_NS, period):
        if not waiting:
            break
        sample = tick - 2 * period
        position = bisect_right(encoder, sample)
        waiting = {index for index in waiting if position <= tasks[index]["latest"]}
        eligible = {
            index for index in waiting
            if tasks[index]["target"] <= position
            and (not tasks[index]["ready"] or ready_tick is not None and sample >= ready_tick)
        }
        if strategy == "cpu_dispatch":
            # Allow preparation while an earlier output is still high.
            start = blackout_end if blackout_start <= tick < blackout_end else tick
            for index in eligible:
                service_done.setdefault(index, start + cpu_service_ns * TICKS_PER_NS)
        for lane in range(2):
            if tick < release[lane]:
                continue
            candidates = sorted(index for index in waiting if tasks[index]["lane"] == lane)
            if strategy == "ordered_dma":
                candidates = candidates[:1]
            for index in candidates:
                if index not in eligible:
                    continue
                if strategy == "cpu_dispatch" and tick < service_done[index]:
                    continue
                launch = tick + period
                launches[index] = launch / TICKS_PER_NS
                width_ticks = tasks[index]["width"] * 50 * TICKS_PER_NS
                release[lane] = launch + ((width_ticks + period - 1) // period) * period
                waiting.remove(index)
                break
    return launches


def sweep(case, mhz, strategy, **options):
    """Evaluate all discrete 1/6 ns PIO clock phases and report worst outcomes."""
    results = [score(case, pio_replay(case, mhz, phase, strategy, **options))
               for phase in range(6000 // mhz)]
    valid_latencies = [s["max_latency_ns"] for s in results if s["max_latency_ns"] is not None]
    return dict(phases=len(results), on_time_min=min(s["on_time"] for s in results),
                misses_max=max(s["misses"] for s in results),
                unexpected_max=max(s["unexpected"] for s in results),
                over_250_ns_max=max(s["over_250_ns"] for s in results),
                max_latency_ns=max(valid_latencies, default=None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="JSON recorded by test_timing_benchmark")
    parser.add_argument("--json", type=Path, help="also save full phase-sweep results")
    args = parser.parse_args()
    results = []
    for case in json.loads(args.trace.read_text()):
        asic = score(case, case["asic_launch_ns"])
        assert asic["misses"] == asic["unexpected"] == 0, (case["name"], asic)
        pio = {}
        for mhz in (120, 150):
            pio[f"ordered_dma_{mhz}"] = sweep(case, mhz, "ordered_dma")
            pio[f"full_lookahead_{mhz}"] = sweep(case, mhz, "full_lookahead")
        for busy in (0, 250, 500, 1000, 2000):
            for service in (0, 100, 500):
                key = f"cpu_150_busy_{busy}_service_{service}"
                pio[key] = sweep(case, 150, "cpu_dispatch",
                                 cpu_busy_ns=busy, cpu_service_ns=service)
        results.append(dict(workload=case["name"], asic=asic, pio=pio))
        ordered = pio["ordered_dma_150"]
        ideal = pio["full_lookahead_150"]
        cpu = pio["cpu_150_busy_1000_service_100"]
        print(f"{case['name']:29} ASIC {asic['on_time']} / {asic['max_latency_ns']!s:>5} ns"
              f"   ordered DMA {ordered['on_time_min']}   full lookahead {ideal['on_time_min']}"
              f" / {ideal['max_latency_ns'] or 0:7.2f} ns   CPU dispatch {cpu['on_time_min']}")
    if args.json:
        args.json.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()

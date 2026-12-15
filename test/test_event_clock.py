"""Sweep asynchronous encoder phase without changing the two-stage synchronizer."""

import json
import os
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

from test_event import Board


async def measure(dut, period_ps, phase_ps):
    board = Board(dut, clock_half_ps=period_ps // 2)
    await board.initialize()
    pulse_width_ps = 200_000
    pulse_clocks = pulse_width_ps // period_ps
    await board.submit(0, 1, 1, 1, pulse_clocks, 0)
    assert board.edges == [[], []]
    events = [(clock_event * (period_ps // 2), "clock", clock_event % 2)
              for clock_event in range(2 * (pulse_clocks + 5))]
    events.extend(((phase_ps, "encoder", 1), (phase_ps + 2 * period_ps, "encoder", 0)))
    elapsed = 0
    last_out = 0
    edges = []
    for time, kind, level in sorted(events):
        if time > elapsed:
            await Timer(time - elapsed, unit="ps")
        if kind == "clock":
            dut.clk.value = level
        else:
            dut.ui_in.value = board.inputs | (level << 1)
        await Timer(1, unit="ps")
        elapsed = time + 1
        out = int(dut.uo_out.value) & 3
        if out != last_out:
            edges.append((time, out))
            last_out = out
    (rise, high), (fall, low) = edges
    assert (high, low) == (1, 0)
    assert fall - rise == pulse_width_ps
    latency = rise - phase_ps
    assert 2 * period_ps < latency < 3 * period_ps
    return latency


@cocotb.test()
async def asynchronous_phase_sweep(dut):
    results = []
    for period in (50_000, 25_000, 20_000):
        points = sorted({100, period - 100, period // 2 - 100, period // 2 + 100}
                        | {period * step // 20 + 100 for step in range(1, 20)})
        delays = [await measure(dut, period, phase) for phase in points]
        row = dict(period_ps=period, grid_ps=points, delay_ps=delays,
                   min_ps=min(delays), max_ps=max(delays))
        results.append(row)
        dut._log.info("%d ns clock, %d phases, simulated launch %.1f–%.1f ns",
                      period // 1000, len(points), min(delays) / 1000, max(delays) / 1000)
    Path(os.environ.get("CLOCK_TRACE", "clock-trace.json")).write_text(
        json.dumps(results, indent=2) + "\n")

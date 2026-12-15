"""Matched pulse durations and position windows in physical time at both clocks."""

import json
import os
from pathlib import Path

import cocotb

from test_scheduler_policy import replay
from compare_queue_models import service, paired_branches
from scheduler_workloads import task, case, workloads, reference


async def matched(dut, sample, mhz, expected_policy):
    name, tasks, positions, ready, base = sample
    scale = mhz // 20
    scaled_tasks = [(lane, start, end, width * scale, gated)
                    for lane, start, end, width, gated in tasks]
    scaled_positions = [p for p in positions for _ in range(scale)]
    scaled_ready = None if ready is None else ready * scale
    observed = await replay(dut, scaled_tasks, scaled_positions, scaled_ready, base, 500_000 // mhz)
    assert observed == reference(scaled_tasks, scaled_positions, scaled_ready, expected_policy)
    times = [None if t is None else t * (6000 // mhz) for t in observed[0]]
    if expected_policy == 3:
        assert times == service(tasks, positions, ready, mhz, "all"), name
    return observed[1].count(3)


@cocotb.test()
async def same_duration_replay(dut):
    policy = int(os.environ["ARBITRATION"])
    assert policy in (0, 3, 4)
    rows = []
    for sample in workloads():
        counts = [await matched(dut, sample, mhz, 0 if policy == 0 else 3)
                  for mhz in (20, 40)]
        rows.append(dict(name=sample[0], scores=counts))
    Path(os.environ.get("SERVICE_TRACE", "service-trace.json")).write_text(json.dumps(rows, indent=2) + "\n")
    dut._log.info("20 and 40 MHz completions: %s", [sum(r["scores"][i] for r in rows) for i in (0, 1)])


@cocotb.test()
async def unknown_readiness_same_order(dut):
    for settings in paired_branches():
        if settings["mhz"] != 120:
            continue  # Same task pair at both PIO frequencies.
        ticks, lane = settings["clocks"], settings["lane"]
        tasks = [task(lane, 1, 2, settings["gated_width"], True), task(lane, 2, 2, ticks)]
        for ready, count in ((0, 2), (None, 1)):
            sample = case("pair", tasks, [ticks] * 3, ready)
            assert await matched(dut, sample, 20, 3) == count

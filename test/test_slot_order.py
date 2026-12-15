"""Test assigning priorities by slot number, without adding hardware comparators."""

import json
import os
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

from test_scheduler_policy import clock, reset, submit
from scheduler_workloads import MASK, reference, workloads


async def assigned_replay(dut, tasks, positions, ready, base, known):
    # The first k records arrive as a batch. Later requests can only use free slots.
    order = sorted(range(known), key=lambda i: (tasks[i][2], tasks[i][3], i))
    order.extend(range(known, len(tasks)))
    await reset(dut, base)
    for slot, original in enumerate(order):
        def key(i):
            return tasks[i][2], tasks[i][3], i
        index = sum(key(i) < key(original) for i in order[:slot])
        await submit(dut, slot, original + 1, tasks[original], base, index)
    observed = [None] * len(tasks)
    states = [None] * len(tasks)
    active = {}
    for tick, position in enumerate(positions):
        dut.position.value = (base + position) & MASK
        dut.action_ready.value = ready is not None and tick >= ready
        await clock(dut)
        for lane in (0, 1):
            if int(dut.pulses.value) & (1 << lane):
                active.setdefault(lane, tick)
            elif lane in active:
                start = active.pop(lane)
                # Widths in the deterministic benchmark are unique per lane.
                idx, = [i for i, t in enumerate(tasks) if t[0] == lane and t[3] == tick - start]
                assert observed[idx] is None
                observed[idx] = start
    assert not active
    for slot, idx in enumerate(order):
        dut.host_slot.value = slot
        await Timer(1, unit="ns")
        assert int(dut.host_id.value) == idx + 1
        states[idx] = int(dut.host_state.value)
        if observed[idx] is not None:
            assert int(dut.host_start_position.value) == (base + positions[observed[idx]]) & MASK
    policy = int(os.environ["ARBITRATION"])
    expect = reference([tasks[i] for i in order], positions, ready, 3 if policy == 4 else policy)
    assert [observed[i] for i in order] == expect[0]
    assert [states[i] for i in order] == expect[1]
    if known == len(tasks) or policy in (3, 4):
        assert (observed, states) == reference(tasks, positions, ready, 3)
    return states.count(3)


@cocotb.test()
async def slot_assignment(dut):
    rows = []
    for name, tasks, positions, ready, base in workloads():
        scores = []
        for later in (0, 1, 2):
            scores.append(await assigned_replay(dut, tasks, positions, ready, base,
                                                 max(len(tasks) - later, 0)))
        rows.append(dict(name=name, scores=scores))
    Path(os.environ.get("SLOT_TRACE", "slot-trace.json")).write_text(json.dumps(rows, indent=2) + "\n")
    dut._log.info("Completions with 0, 1, 2 unknown descriptors: %s",
                  [sum(r["scores"][i] for r in rows) for i in range(3)])


@cocotb.test()
async def insert_after_encoder_has_started(dut):
    # A previously accepted long pulse and an urgent later request, one lane.
    # Move the encoder while only the older descriptor is known to the chip.
    policy = int(os.environ["ARBITRATION"])
    for old_slot in (0, 3):
        for base in (0, MASK - 1):
            await reset(dut, base)
            await submit(dut, old_slot, 1, (0, 2, 4, 12, False), base)
            dut.position.value = (base + 1) & MASK
            for _ in range(10):
                await clock(dut)
            await submit(dut, 3 - old_slot, 2, (0, 2, 2, 3, False), base, 0)
            pulses = []
            old = 0
            for tick in range(36):
                dut.position.value = (base + 2 + tick // 8) & MASK
                await clock(dut)
                new = int(dut.pulses.value)
                if new != old:
                    pulses.append(tick)
                old = new
            both = policy in (3, 4) or old_slot == 3
            assert pulses == ([0, 3, 4, 16] if both else [0, 12])
            dut.host_slot.value = 3 - old_slot
            await Timer(1, unit="ns")
            assert int(dut.host_state.value) == (3 if both else 6)

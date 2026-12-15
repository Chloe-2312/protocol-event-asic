"""Check each scheduler variant against an independent replay and offline oracle."""

import json
import os
from pathlib import Path
import sys

import cocotb
from cocotb.triggers import Timer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scheduler_workloads import MASK, oracle, reference, workloads


async def clock(dut, half_ps=25_000):
    dut.clk.value = 0
    await Timer(half_ps, unit="ps")
    dut.clk.value = 1
    await Timer(half_ps, unit="ps")


async def reset(dut, base):
    dut.rst_n.value = 0
    dut.position.value = base
    dut.submit.value = 0
    dut.release_i.value = 0
    dut.host_slot.value = 0
    dut.insert_at.value = 3
    dut.task_id.value = 0
    dut.target.value = 0
    dut.latest.value = 0
    dut.width_cycles.value = 0
    dut.output_select.value = 0
    dut.require_ready.value = 0
    dut.action_ready.value = 0
    await clock(dut)
    dut.rst_n.value = 1


async def submit(dut, slot, task_id, record, base, insert_at=3):
    lane, target, latest, width, gated = record
    dut.submit.value = 1
    dut.host_slot.value = slot
    dut.insert_at.value = insert_at
    dut.task_id.value = task_id
    dut.target.value = (base + target) & MASK
    dut.latest.value = (base + latest) & MASK
    dut.width_cycles.value = width
    dut.output_select.value = lane
    dut.require_ready.value = gated
    await clock(dut)
    dut.submit.value = 0


async def replay(dut, tasks, positions, ready, base, half_ps=25_000):
    await reset(dut, base)
    for slot, record in enumerate(tasks):
        index = sum((t[2], t[3]) <= (record[2], record[3]) for t in tasks[:slot])
        await submit(dut, slot, slot + 1, record, base, index)
    starts = [None, None]
    pulses = {}
    for tick, position in enumerate(positions):
        dut.position.value = (base + position) & MASK
        dut.action_ready.value = ready is not None and tick >= ready
        await clock(dut, half_ps)
        for lane in range(2):
            if int(dut.pulses.value) & (1 << lane):
                if starts[lane] is None:
                    starts[lane] = tick
            elif starts[lane] is not None:
                key = (lane, tick - starts[lane])
                assert key not in pulses
                pulses[key] = starts[lane]
                starts[lane] = None
    assert starts == [None, None]
    results, states = [], []
    for slot, task in enumerate(tasks):
        dut.host_slot.value = slot
        await Timer(1, unit="ns")
        assert int(dut.host_id.value) == slot + 1
        states.append(int(dut.host_state.value))
        launch = pulses.pop((task[0], task[3]), None)
        results.append(launch)
        if launch is not None:
            assert int(dut.host_start_position.value) == (base + positions[launch]) & MASK
    assert not pulses
    return results, states


@cocotb.test()
async def compare_arbitration(dut):
    policy = int(os.environ["ARBITRATION"])
    results = []
    for name, tasks, positions, ready, base in workloads():
        observed = await replay(dut, tasks, positions, ready, base)
        expected = reference(tasks, positions, ready, 3 if policy == 4 else policy)
        assert observed == expected, (name, observed, expected)
        achieved = sum(value is not None for value in observed[0])
        ceiling = oracle(tasks, positions, ready)
        assert achieved <= ceiling
        results.append(dict(workload=name, complete=achieved, oracle=ceiling,
                            launches=observed[0], states=observed[1]))
    out = Path(os.environ.get("POLICY_TRACE", "policy-trace.json"))
    out.write_text(json.dumps(results, indent=2) + "\n")
    dut._log.info("Policy %d: %d workloads, %d actions, offline ceiling %d",
                  policy, len(results), sum(row["complete"] for row in results),
                  sum(row["oracle"] for row in results))


@cocotb.test()
async def replacement_updates_same_lane_precedence_after_wrap(dut):
    base = MASK - 1
    await reset(dut, base)
    await submit(dut, 0, 1, (0, 1, 1, 2, False), base)
    await submit(dut, 1, 2, (0, 3, 3, 3, False), base)
    dut.position.value = (base + 1) & MASK
    for _ in range(3):
        await clock(dut)
    dut.host_slot.value = 0
    await Timer(1, unit="ns")
    assert int(dut.host_state.value) == 3
    dut.release_i.value = 1
    await clock(dut)
    dut.release_i.value = 0
    await submit(dut, 0, 3, (0, 3, 5, 8, False), base)

    dut.position.value = (base + 3) & MASK
    await clock(dut)
    winner = 0 if int(os.environ["ARBITRATION"]) == 0 else 1
    dut.host_slot.value = winner
    await Timer(1, unit="ns")
    assert int(dut.host_state.value) == 2
    assert int(dut.host_id.value) == (3 if winner == 0 else 2)
    dut.host_slot.value = 1 - winner
    await Timer(1, unit="ns")
    assert int(dut.host_state.value) == 5
    assert int(dut.pulses.value) == 1

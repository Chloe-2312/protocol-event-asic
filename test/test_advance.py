"""Replay the same batches at 40 MHz, checking pulse widths, positions, IDs and states."""
import cocotb
from cocotb.triggers import Timer
import os
import json
from pathlib import Path
from test_scheduler_policy import clock, reset, submit, replay, MASK
from advance_workloads import suite, validation, rescale, explain, eligible_count, case, task
import random


@cocotb.test()
async def reservations(dut):
    policy = int(os.environ["ARBITRATION"])
    results = []
    dut.linked.value = dut.parent.value = dut.on_failure.value = 0
    workloads = validation if os.environ.get("ADVANCE_VALIDATION") == "1" else suite
    for group, original, seed in workloads():
        sample = rescale(original, 2)
        name, jobs, positions, ready, base = sample
        dut.step_budget.value = seed*2
        observed = await replay(dut,jobs,positions,ready,base,12_500)
        assert observed == explain(sample,seed*2,policy), (name,observed,explain(sample,seed*2,policy))
        n = eligible_count(sample)
        results.append(dict(group=group,name=name,eligible=n,done=observed[1].count(3),
                            starts=observed[0],state=observed[1]))
    Path(os.environ["ADVANCE_TRACE"]).write_text(json.dumps(results,indent=1)+"\n")
    dut._log.info("%d workloads, %d completions, %d externally feasible", len(results),
                  sum(r["done"] for r in results),sum(r["eligible"] for r in results))


async def chain_replay(dut,sample,links,seed):
    name,jobs,positions,ready,base = sample
    dut.step_budget.value = seed
    await reset(dut,base)
    for i,rec in enumerate(jobs):
        dut.linked.value = int(i in links)
        parent, fail = links.get(i,(0,False))
        dut.parent.value = parent
        dut.on_failure.value = fail
        await submit(dut,i,100+i,rec,base)
    observed = [None]*len(jobs)
    active = {}
    for tick,p in enumerate(positions):
        dut.position.value = (base+p)&MASK
        dut.action_ready.value = ready is not None and tick >= ready
        await clock(dut,12_500)
        for lane in (0,1):
            if int(dut.pulses.value) & (1<<lane):
                active.setdefault(lane,tick)
            elif lane in active:
                t = active.pop(lane)
                i, = [j for j,r in enumerate(jobs) if r[0] == lane and r[3] == tick-t]
                assert observed[i] is None
                observed[i] = t
    assert not active
    states = []
    for i,launch in enumerate(observed):
        dut.host_slot.value = i
        await Timer(1,unit="ns")
        assert int(dut.host_id.value) == 100+i
        states.append(int(dut.host_state.value))
        if launch is not None:
            assert int(dut.host_start_position.value) == (base+positions[launch]) & MASK
    expected = explain(sample,seed,int(os.environ["ARBITRATION"]),links)
    assert (observed, states) == expected, (name,observed,states,expected)
    return states


@cocotb.test()
async def dependency_graphs(dut):
    rng = random.Random(74431)
    for index in range(400):
        widths = rng.sample(range(2,26),4)
        jobs,links = [],{}
        for i in range(4):
            start = rng.randrange(1,5)
            jobs.append(task(rng.randrange(2),start,start+rng.randrange(4),widths[i],rng.random()<.3))
            if i and rng.random() < .82:
                links[i] = rng.randrange(i),rng.random()<.35
        periods = [rng.randrange(6,32) for _ in range(7)]
        sample = case(f"dag_{index}",jobs,periods,rng.choice([None,0,rng.randrange(sum(periods))]),
                      base=MASK-1 if index%4==0 else 0)
        sample[2].extend([8]*5)
        await chain_replay(dut,sample,links,18)


@cocotb.test()
async def stopped_belt_and_disabled_reservation(dut):
    for budget in (0,8):
        sample = case("stopped", [task(0,1,3,24), task(0,2,2,3)],[48,8,8])
        states = await chain_replay(dut,sample,{},budget)
        assert states == [3,3]

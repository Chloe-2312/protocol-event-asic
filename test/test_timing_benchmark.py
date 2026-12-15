"""Replay matched timing workloads through the ASIC's public pins."""

import json
import os
from pathlib import Path

import cocotb

from test_event import Board, OK, firmware
from forg_loader import packet
from i2c_peer import Peer


CLOCK_NS = 50
COMPLETE, EXPIRED, CONFLICT = 3, 4, 6


def task(lane, target, latest, width, status=COMPLETE, *, ready=False, launch=None):
    return dict(lane=lane, target=target, latest=latest, width=width, ready=ready,
                expected=status, launch=target if launch is None else launch)


ORDERED = [
    task(0, 1, 1, 10), task(1, 2, 2, 11),
    task(0, 3, 3, 12), task(1, 4, 4, 13),
]
BURST = [
    task(0, 1, 1, 5), task(1, 1, 1, 6),
    task(0, 2, 2, 7), task(1, 2, 2, 8),
]
BLOCKED_HEAD = [
    task(0, 1, 4, 4, EXPIRED, ready=True),
    task(0, 2, 2, 6), task(1, 2, 2, 7),
]
LATE_HEAD = [
    task(0, 1, 4, 4, ready=True, launch=3),
    task(0, 2, 2, 6), task(1, 2, 2, 7),
]
EARLY_HEAD = [
    task(0, 1, 4, 4, ready=True), task(0, 2, 2, 6), task(1, 2, 2, 7),
]
COLLISION = [
    task(0, 1, 1, 32), task(0, 2, 2, 5, CONFLICT), task(1, 2, 2, 6),
]
RETRY = [
    task(0, 1, 1, 17), task(0, 2, 3, 5, launch=2), task(1, 2, 2, 6),
]
FOUR_DUE = [
    task(0, 1, 1, 5), task(1, 1, 1, 6),
    task(0, 1, 1, 7), task(1, 1, 1, 8),
]


async def run_case(dut, name, tasks, periods, *, ready_at=None, i2c=None, host=None):
    dut._log.info("Replay workload %s", name)
    peer = Peer() if i2c is not None else None
    if peer:
        peer.hang_on_fall = i2c == "stalled"
    board = Board(dut, peer)
    await board.initialize()
    if peer:
        assert await board.command(0x17, 0, 0x81) == OK
        await board.load(firmware("i2c_probe.asm"))
    for slot, desc in enumerate(tasks):
        await board.submit(slot, slot + 1, desc["target"], desc["latest"],
                           desc["width"], desc["lane"], ready=desc["ready"])
    if peer:
        assert await board.command(0x14) == OK
        await board.cycles(7000)
        assert peer.stuck_scl == (i2c == "stalled")
        assert bool(board.previous & 8) == (i2c == "stalled")

    zero = board.cycle + 1
    encoder = []
    ready_ns = None
    if ready_at == 0:
        await board.set_pin(5, True)
        ready_ns = 0
    for position, period in enumerate(periods, 1):
        if host == "spi" and position == 1:
            await board.frame(packet(0x16), encoder_edge=True)
            encoder.append((board.encoder_edge_at - zero) * CLOCK_NS)
            continue
        encoder.append((board.cycle + 1 - zero) * CLOCK_NS)
        await board.step()
        if ready_at == position:
            ready_ns = (board.cycle + 1 - zero) * CLOCK_NS
            await board.set_pin(5, True, cycles=0)
        await board.cycles(period - 8)
    await board.cycles(50)
    end_ns = (board.cycle - zero) * CLOCK_NS
    if i2c == "stalled":
        await board.cycles(20_000)
        assert (await board.command(0x16) >> 24) & 7 == 4

    pulses = {}
    for lane, edges in enumerate(board.edges):
        assert len(edges) % 2 == 0
        for rise, fall in zip(edges[::2], edges[1::2]):
            assert (rise[1], fall[1]) == (1, 0)
            width = fall[0] - rise[0]
            key = (lane, width)
            assert key not in pulses
            pulses[key] = ((rise[0] - zero) * CLOCK_NS, rise[2])

    results = []
    for slot, desc in enumerate(tasks):
        assert await board.command(0x22, slot) == (desc["expected"] << 16) | (slot + 1)
        pulse = pulses.pop((desc["lane"], desc["width"]), None)
        if desc["expected"] == COMPLETE:
            position = await board.command(0x24, slot)
            assert position == desc["launch"]
            assert pulse is not None and pulse[0] >= encoder[position - 1]
            if i2c == "stalled":
                assert pulse[1], "expected the pulse before the protocol timed out"
            results.append(pulse[0])
        else:
            assert pulse is None
            results.append(None)
    assert not pulses
    return dict(name=name, tasks=tasks, encoder_ns=encoder, ready_ns=ready_ns,
                end_ns=end_ns, i2c=i2c, host=host, asic_launch_ns=results)


@cocotb.test()
async def replay_timing_workloads(dut):
    cases = [
        ("ordered_steady", ORDERED, [24] * 6, {}),
        ("variable_speed_dual_output", BURST, [8, 18, 10, 22], {}),
        ("ready_already_high", EARLY_HEAD, [20] * 6, {"ready_at": 0}),
        ("ready_never_asserts", BLOCKED_HEAD, [20] * 6, {}),
        ("ready_arrives_late", LATE_HEAD, [20] * 6, {"ready_at": 3}),
        ("same_output_conflict", COLLISION, [8] * 6, {}),
        ("same_output_retry", RETRY, [8, 20, 12, 12], {}),
        ("four_due_two_outputs", FOUR_DUE, [24] * 4, {}),
        ("i2c_normal", ORDERED, [24] * 6, {"i2c": "normal"}),
        ("i2c_stalled", ORDERED, [24] * 6, {"i2c": "stalled"}),
        ("status_frame_and_i2c_stall", ORDERED, [24] * 6,
         {"i2c": "stalled", "host": "spi"}),
    ]
    results = [await run_case(dut, name, tasks, periods, **options)
               for name, tasks, periods, options in cases]
    assert results[0]["asic_launch_ns"] == results[8]["asic_launch_ns"] == results[9]["asic_launch_ns"]
    concurrent = results[-1]
    first_encoder = concurrent["encoder_ns"][0]
    assert concurrent["asic_launch_ns"][0] - first_encoder == 2 * CLOCK_NS
    path = Path(os.environ.get("TIMING_TRACE", "timing-trace.json"))
    path.write_text(json.dumps(results, indent=2) + "\n")
    dut._log.info("Validated and recorded %d matched ASIC workloads", len(results))

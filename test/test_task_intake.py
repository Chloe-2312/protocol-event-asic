"""Measure admission latency through the full host SPI interface."""

import json
import os
from pathlib import Path

import cocotb

from test_event import BAD_ARGUMENT, BAD_PACKET, INCOMPLETE, OK, Board
from event_host import task_packets
from forg_loader import packet


async def compare_upload(dut, packed, *, moving):
    board = Board(dut)
    await board.initialize()
    request = task_packets(0, 0x1234, 14, 14, 13, 0, packed=packed)
    frames = request + [packet(0)]
    start = board.cycle
    for frame in frames:
        assert await board.frame(frame, encoder_edge=moving) == OK
    elapsed = board.cycle - start

    if moving:
        if len(frames) < 14:
            await board.step(14 - len(frames))
        await board.step()
        await board.cycles(20)
        completed = packed
        assert await board.command(0x22) == (0x00031234 if completed else 0x00041234)
        if completed:
            (rise, _, _), (fall, _, _) = board.edges[0]
            assert fall - rise == 13
            assert await board.command(0x24) == 14
        else:
            assert board.edges[0] == []
        assert board.edges[1] == []
    return dict(frames=len(frames), cycles=elapsed,
                moving=moving, triggered=bool(board.edges[0]))


@cocotb.test()
async def packed_transfer_and_admission_deadline(dut):
    results = {"legacy_idle": await compare_upload(dut, False, moving=False),
               "packed_idle": await compare_upload(dut, True, moving=False),
               "legacy_moving": await compare_upload(dut, False, moving=True),
               "packed_moving": await compare_upload(dut, True, moving=True)}
    assert results["legacy_idle"]["frames"] == 17
    assert results["packed_idle"]["frames"] == 10
    assert results["packed_idle"]["cycles"] < results["legacy_idle"]["cycles"]

    board = Board(dut)
    await board.initialize()
    frames = task_packets(0, 0x2345, 2, 3, 12, 1, require_ready=True, packed=True)
    for frame in frames[:-2]:
        await board.frame(frame)
    corrupt = bytearray(frames[-2])
    corrupt[-1] ^= 1
    await board.frame(corrupt)
    assert await board.frame(packet(0)) == BAD_PACKET
    assert await board.command(0x47, 3, 1) == BAD_ARGUMENT
    assert await board.command(0x21) == INCOMPLETE
    assert await board.command(0x20, 14, 3) == OK  # Legacy byte write can finish the record.
    assert await board.command(0x21) == OK
    await board.step(2)
    assert board.edges == [[], []]
    await board.set_pin(5, True)
    await board.cycles(20)
    assert await board.command(0x22) == 0x00032345
    assert await board.command(0x24) == 2
    assert board.edges[1][1][0] - board.edges[1][0][0] == 12
    Path(os.environ.get("INTAKE_TRACE", "intake-trace.json")).write_text(
        json.dumps(results, indent=2) + "\n")
    dut._log.info("Submission and response receipt: %s", results)

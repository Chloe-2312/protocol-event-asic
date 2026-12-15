"""Submit during live motion. Host lag is injected time, not measured CPU service."""

import json
from pathlib import Path
import os
import cocotb
from test_event import Board, OK
from event_host import task_packets
from forg_loader import packet


class MovingBoard(Board):
    origin = None

    async def cycles(self, n=1):
        if self.origin is None:
            return await super().cycles(n)
        # 20 MHz system clock. One rising edge per 10 us, starting at 10 us.
        while n:
            elapsed = self.cycle - self.origin
            phase = elapsed % 200
            high = elapsed >= 200 and phase < 100
            self.dut.ui_in.value = (self.inputs & ~2) | (int(high) << 1)
            count = min(n, 100 - phase % 100)
            await super().cycles(count)
            n -= count


async def run(dut, spacing, lag, packed, pipelined):
    board = MovingBoard(dut)
    await board.initialize()
    board.origin = board.cycle
    await board.cycles(20 * lag)
    start = board.cycle
    times = []
    for slot in range(4):
        pos = (slot + 1) * spacing // 10
        frames = task_packets(slot, slot + 1, pos, pos, 200, slot % 2, packed=packed)
        for frame in frames:
            assert await board.frame(frame) == OK
        times.append(board.cycle - board.origin)
        # In a pipeline, the next command clocks out the previous response.
        if slot == 3 or not pipelined:
            assert await board.frame(packet(0)) == OK
    elapsed = board.cycle - start
    await board.cycles(max(0, 20 * (4 * spacing + 20) - (board.cycle - board.origin)))
    board.origin, origin = None, board.origin
    observed = []
    for slot in range(4):
        result = await board.command(0x22, slot)
        assert result & 0xffff == slot + 1
        state = result >> 16
        assert state in (3, 4)
        observed.append(int(state == 3))
        if state == 3:
            assert await board.command(0x24, slot) == (slot + 1) * spacing // 10
    for lane, edges in enumerate(board.edges):
        indices = [i for i, done in enumerate(observed) if done and i % 2 == lane]
        assert len(edges) == 2 * len(indices)
        for i, rise, fall in zip(indices, edges[::2], edges[1::2]):
            assert fall[0] - rise[0] == 200
            target = (i+1) * spacing * 20
            offset = rise[0] - origin - 1 - target
            assert 2 <= offset < 200
    return dict(spacing_us=spacing, lag_us=lag, packed=packed, pipelined=pipelined,
                submit_frame_end_cycles=times, transfer_us=elapsed/20,
                on_time=observed, count=sum(observed))


@cocotb.test()
async def live_motion(dut):
    rows = []
    for packed in (False, True):
        for pipelined in (False, True):
            for spacing in (150, 200, 250, 300):
                for lag in (0, 50, 100, 200, 400):
                    rows.append(await run(dut, spacing, lag, packed, pipelined))
    Path(os.environ.get("LAG_TRACE", "lag-trace.json")).write_text(json.dumps(rows, indent=2) + "\n")

"""Two unknown ready histories with identical jobs, using SPI and real output pins."""

import json
import os
from pathlib import Path

import cocotb

from test_event import Board
from event_host import task_packets


@cocotb.test()
async def readiness_history_pairs(dut):
    rows = []
    for first_us, second_us in ((20, 20), (100, 50), (50, 100), (200, 100), (100, 200)):
        # In each pair task A may start at either position if the qualifier
        # is high. Task B must start at position 2, with no such qualifier.
        for has_ready in (False, True):
            board = Board(dut)
            await board.initialize()
            a_width = first_us * 10
            b_width = second_us * 20
            frames = task_packets(0, 1, 1, 2, a_width, 0, True, packed=True)
            await board.send(frames)
            await board.send(task_packets(1, 2, 2, 2, b_width, 0, packed=True))
            # No more SPI traffic until both windows have closed.
            await board.set_pin(5, has_ready)
            start = board.cycle + 1
            for period in (first_us, second_us):
                await board.step()
                await board.cycles(period * 20 - 8)
            await board.step()
            edges = [t - start for t, _, _ in board.edges[0]]
            expected = [2, 2 + a_width] if has_ready else []
            expected += [first_us * 20 + 2, (first_us + second_us) * 20 + 2]
            assert edges == expected and board.edges[1] == []
            assert await board.command(0x22, 0) == ((3 if has_ready else 4) << 16) | 1
            assert await board.command(0x22, 1) == (3 << 16) | 2
            assert await board.command(0x24, 1) == 2
            rows.append(dict(first_us=first_us, second_us=second_us, ready=has_ready,
                             edges_cycles=edges, pulse_count=len(edges)//2))
    Path(os.environ.get("WINDOW_TRACE", "window-trace.json")).write_text(json.dumps(rows, indent=2) + "\n")

"""End-to-end insertion, retention and reuse on the ranked + packed build."""

import cocotb
from test_event import Board, OK, BAD_ARGUMENT, SLOT_OCCUPIED
from event_host import task_packets


@cocotb.test()
async def ranked_submit_and_reuse(dut):
    board = Board(dut)
    await board.initialize()

    async def post(slot, ident, target, latest, width, rank=None):
        await board.send(task_packets(slot, ident, target, latest, width, 0,
                                      packed=True, insert_at=rank))

    await post(0, 100, 2, 4, 12)
    await board.step()
    await post(3, 101, 2, 2, 3, 0)
    assert await board.command(0x21, 1, 5) == BAD_ARGUMENT
    assert await board.command(0x21, 3, 1) == SLOT_OCCUPIED
    assert await board.command(0x23, 3) == BAD_ARGUMENT
    await board.step(4)
    assert [fall[0] - rise[0] for rise, fall in zip(board.edges[0][::2], board.edges[0][1::2])] == [3, 12]
    for slot, ident in ((3, 101), (0, 100)):
        assert await board.command(0x22, slot) == (3 << 16) | ident
        assert await board.command(0x24, slot) == 2
    # Retain two results until after a new submission, then release out of order.
    await post(2, 102, 6, 10, 11, 1)
    assert await board.command(0x23, 3) == OK
    await post(3, 103, 6, 7, 7, 0)
    assert await board.command(0x23, 0) == OK
    await post(0, 104, 6, 9, 9, 1)
    await post(1, 105, 6, 6, 2, 0)
    await board.step(6)
    await board.cycles(20)
    edges = board.edges[0]
    assert [fall[0] - rise[0] for rise, fall in zip(edges[::2], edges[1::2])] == [3, 12, 2, 7, 9, 11]
    for slot, ident in ((2, 102), (3, 103), (0, 104), (1, 105)):
        assert await board.command(0x22, slot) == (3 << 16) | ident
        assert await board.command(0x23, slot) == OK
    assert board.edges[1] == []

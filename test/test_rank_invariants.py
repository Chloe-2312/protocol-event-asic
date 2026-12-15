"""Check every reachable rank ordering and every legal insertion/removal from it."""

from itertools import permutations
import cocotb
from test_scheduler_policy import clock, reset, submit


async def check_ranks(dut, order):
    ranks = dut.host_order.rank
    assert int(dut.host_order.occupied.value) == len(order)
    for rank, slot in enumerate(order):
        assert int(ranks[slot].value) == rank


async def prepare(dut, order):
    await reset(dut, 0)
    for slot in order:
        await submit(dut, slot, slot + 1, (0, 1, 1, 2, False), 0, 3)
    dut.position.value = 2
    await clock(dut)  # Pending -> expired, making every release legal.
    await check_ranks(dut, order)


@cocotb.test()
async def rank_transition_graph(dut):
    inserts = removes = states = 0
    for size in range(5):
        for order in permutations(range(4), size):
            states += 1
            for slot in order:
                await prepare(dut, order)
                dut.host_slot.value = slot
                dut.release_i.value = 1
                await clock(dut)
                await check_ranks(dut, [s for s in order if s != slot])
                removes += 1
            for slot in sorted(set(range(4)) - set(order)):
                for index in range(4):
                    await prepare(dut, order)
                    await submit(dut, slot, 9, (1, 3, 4, 5, False), 0, index)
                    expected = list(order)
                    expected.insert(index, slot)
                    await check_ranks(dut, expected)
                    inserts += 1
    assert (states, inserts, removes) == (65, 256, 196)
    dut._log.info("Rank checks passed: %d states, %d inserts, %d removals", states, inserts, removes)

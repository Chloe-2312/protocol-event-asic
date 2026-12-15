"""Deterministic scheduler replay and a small offline scheduling oracle."""

from itertools import permutations
import random


MASK = (1 << 32) - 1
COMPLETE, EXPIRED, CONFLICT = 3, 4, 6


def task(lane, target, latest, width, ready=False):
    return lane, target, latest, width, ready


def case(name, tasks, periods, ready=None, base=0):
    positions = [pos for pos, clocks in enumerate(periods, 1) for _ in range(clocks)]
    positions.extend([len(periods) + 1] * (max(t[3] for t in tasks) + 2))
    return name, tasks, positions, ready, base


def workloads():
    urgent = [task(0, 1, 3, 9), task(0, 1, 1, 3), task(1, 1, 1, 4)]
    yield case("earlier_deadline", urgent, [6] * 5)
    yield case("wraparound", urgent, [6] * 5, base=MASK - 1)
    yield case("short_equal_deadline", [task(0, 1, 1, width) for width in (12, 2, 3)], [9] * 4)
    yield case("long_earlier_deadline", [task(0, 1, 2, 2), task(0, 1, 1, 13)], [6] * 4)
    yield case("reserve_for_next_position", [task(0, 1, 4, 12), task(0, 2, 2, 2)], [6] * 5)
    yield case("late_readiness", [task(0, 1, 4, 3, True), task(0, 2, 2, 4)], [6] * 5, ready=15)

    rng = random.Random(2312)
    for cohort in ("staggered", "burst", "ready_jitter", "one_lane"):
        for index in range(160):
            periods = [rng.randint(3, 18) for _ in range(7)]
            widths = rng.sample(range(2, 23), 4)
            tasks = []
            for slot in range(4):
                pos = rng.randint(1, 2 if cohort == "burst" else 4)
                lane = 0 if cohort == "one_lane" else rng.randrange(2)
                latest = pos + rng.randrange(4)
                gated = cohort == "ready_jitter" and rng.choice((True, False))
                tasks.append(task(lane, pos, latest, widths[slot], gated))
            ready = rng.choice((None, rng.randrange(sum(periods)))) if cohort == "ready_jitter" else None
            yield case(f"{cohort}_{index:03}", tasks, periods, ready,
                       base=MASK - 2 if index % 8 == 0 else 0)


def legal(task_record, position, tick, ready):
    _, target, latest, _, gated = task_record
    return target <= position <= latest and (not gated or ready is not None and tick >= ready)


def reference(tasks, positions, ready, policy):
    """Return independent expected launches and terminal states for this policy."""
    results = [None] * len(tasks)
    states = [None] * len(tasks)
    available = [0, 0]
    was_blocked = set()
    for tick, position in enumerate(positions):
        for slot, record in enumerate(tasks):
            if states[slot] is None and position > record[2]:
                states[slot] = CONFLICT if slot in was_blocked else EXPIRED
        for lane in range(2):
            eligible = [slot for slot, record in enumerate(tasks)
                        if states[slot] is None and record[0] == lane
                        and legal(record, position, tick, ready)]
            if not eligible:
                continue
            if tick < available[lane]:
                was_blocked.update(eligible)
                continue
            if policy == 0:
                winner = min(eligible)
            elif policy == 3:
                winner = min(eligible, key=lambda slot: (tasks[slot][2], tasks[slot][3], slot))
            else:
                winner = min(eligible, key=lambda slot: (tasks[slot][2], slot))
            was_blocked.update(slot for slot in eligible if slot != winner)
            results[winner] = tick
            states[winner] = COMPLETE
            available[lane] = tick + tasks[winner][3] + 1
    assert all(state is not None for state in states)
    return results, states


def oracle(tasks, positions, ready):
    """Maximize completed actions with advance knowledge and deliberate idling."""
    score = 0
    for lane in range(2):
        items = [record for record in tasks if record[0] == lane]
        best = 0
        for order in permutations(items):
            available = 0
            count = 0
            for record in order:
                launch = next((tick for tick in range(available, len(positions))
                               if legal(record, positions[tick], tick, ready)), None)
                if launch is not None:
                    count += 1
                    available = launch + record[3] + 1
            best = max(best, count)
        score += best
    return score

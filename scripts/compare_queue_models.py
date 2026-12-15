"""Service-window comparison on equal synchronized inputs, independent of raw pad speed.

A descriptor is visible before time zero. The first qualifying tick can launch a
pulse immediately. Each pulse is followed by one low clock. One time unit is
1/6 ns, so 20, 40, 120 and 150 MHz have exact integer periods. No CPU or DMA
contention is charged. The PIO-like queues are optimistic service models, not
emulated RP2350 instructions. Only the recorded RTL side is a hardware replay.
"""

from argparse import ArgumentParser
from itertools import permutations
from pathlib import Path
from collections import Counter
import json
import random

from scheduler_workloads import workloads, case, task


def service(tasks, positions, ready, mhz, mode, order=None, phase=0, *, edges=None):
    clock = 6000 // mhz
    assert 0 <= phase < clock
    def align(t):
        return ((t - phase + clock - 1) // clock) * clock + phase

    if edges is None:
        edges = {p: i * 300 for i, p in reversed(list(enumerate(positions)))}
    def rank(i):
        lane, start, end, width, gated = tasks[i]
        if mode == "fifo":
            return (i,)
        if mode in ("position", "split_position"):
            return start, end, width, i
        if mode == "shortest":
            return width, end, i
        return end, width, i
    order = sorted(range(len(tasks)), key=rank) if order is None else order
    result = [None] * len(tasks)
    for lane in (0, 1):
        pending = [i for i in order if tasks[i][0] == lane]
        now = phase
        while pending:
            pending = [i for i in pending if now < edges[tasks[i][2] + 1]]
            if not pending:
                break
            # One FIFO, two independently selectable FIFO heads (by ready
            # requirement), or arbitrary lookup among all pending records.
            if mode in ("split", "split_position"):
                heads = {}
                for i in pending:
                    heads.setdefault(tasks[i][4], i)
                candidates = list(heads.values())
            elif mode in ("all", "shortest"):
                candidates = pending
            else:
                candidates = pending[:1]
            future = []
            for i in candidates:
                _, start, end, width, gated = tasks[i]
                release = edges[start]
                expiry = edges[end + 1]
                if gated:
                    release = max(release, ready * 300 if ready is not None else expiry)
                if release <= now:
                    result[i] = now
                    now += ((width * 300 + clock - 1) // clock + 1) * clock
                    pending.remove(i)
                    break
                future.append(min(expiry, release))
            else:
                now = align(min(future))
    return result


def paired_branches():
    # Same descriptors. At position 1 an optional task can run if ready.
    # At position 2 only one pulse fits. No reordering after seeing ready.
    pairs = []
    for ticks in (4, 8, 16, 32, 64, 128, 256, 512):
        for gated_width in (1, ticks // 2, ticks - 1):
            for gated_lane in (0, 1):
                tasks = [task(gated_lane, 1, 2, gated_width, True),
                         task(gated_lane, 2, 2, ticks)]
                branches = [case("pair", tasks, [ticks] * 3, r) for r in (0, None)]
                for mhz in (120, 150):
                    def total(mode, order=None):
                        return sum(sum(t is not None for t in service(ts, ps, r, mhz, mode, order))
                                   for _, ts, ps, r, _ in branches)
                    best_fixed = max(total("fifo", order) for order in permutations(range(2)))
                    assert best_fixed == 2 and total("split") == total("all") == 3
                    pairs.append(dict(mhz=mhz, clocks=ticks, gated_width=gated_width,
                                      lane=gated_lane, best_fixed=best_fixed, split=total("split")))
    return pairs


def slow_pair_comparison(directory):
    captured = json.loads((directory / "window-pairs.json").read_text())
    totals = Counter()
    for first, second in zip(captured[::2], captured[1::2]):
        assert not first["ready"] and second["ready"]
        a, b = first["first_us"] * 20, first["second_us"] * 20
        jobs = [task(0, 1, 2, a // 2, True), task(0, 2, 2, b)]
        edges = {1: 0, 2: a * 300, 3: (a+b) * 300}
        totals["asic"] += first["pulse_count"] + second["pulse_count"]
        for mhz in (120, 150):
            def score(mode, order):
                return sum(t is not None for r in (0, None)
                           for t in service(jobs, None, r, mhz, mode, order, edges=edges))
            totals[f"best_fixed_{mhz}"] += max(score("fifo", o) for o in permutations(range(2)))
            totals[f"split_{mhz}"] += score("split", None)
    return dict(totals)


def holdout():
    """Longer timescales, unseen workloads, no reused random samples.

    The positions and windows are already synchronized. Pulse widths are
    multiples of 1 us and exactly representable at every frequency.
    """
    rng = random.Random(20261212)
    metrics = {}
    for cohort in ("spaced", "burst", "conditional", "one_lane"):
        tally = Counter()
        wins = Counter()
        losses = Counter()
        for _ in range(2500):
            periods = [rng.randint(20, 200) * 20 for _ in range(7)]
            edges = {i+1: sum(periods[:i]) * 300 for i in range(8)}
            jobs = []
            for i in range(4):
                start = i+1 if cohort == "spaced" else rng.randint(1, 2 if cohort == "burst" else 4)
                lane = 0 if cohort == "one_lane" else rng.randrange(2)
                width = rng.randint(2, 15 if cohort == "spaced" else 150) * 20
                gated = cohort == "conditional" and rng.choice((True, False))
                jobs.append(task(lane, start, start+rng.randrange(4), width, gated))
            ready = rng.choice((None, rng.randrange(sum(periods)))) if cohort == "conditional" else None
            counts = {}
            for mhz, modes in ((40, ("all",)), (120, ("position", "deadline", "split",
                                                           "split_position", "all"))):
                for mode in modes:
                    result = service(jobs, None, ready, mhz, mode, edges=edges)
                    counts[f"{mode}_{mhz}"] = sum(t is not None for t in result)
            for k, v in counts.items():
                tally[k] += v
                wins[k] += counts["all_40"] > v
                losses[k] += counts["all_40"] < v
        metrics[cohort] = dict(completed=tally, all40_better=wins, all40_worse=losses)
    return metrics


def compare(directory):
    trace = json.loads((directory / "asic-policy-3.json").read_text())
    samples = list(workloads())
    assert len(samples) == len(trace)
    rows = []
    for (name, tasks, positions, ready, _), rtl in zip(samples, trace):
        assert name == rtl["workload"]
        expected = [None if t is None else 300*t for t in rtl["launches"]]
        assert expected == service(tasks, positions, ready, 20, "all")
        rows.append(dict(name=name, rtl=rtl["complete"]))
        for mhz in (20, 40, 120, 150):
            for mode in ("fifo", "position", "deadline", "split", "split_position", "all", "shortest"):
                result = service(tasks, positions, ready, mhz, mode)
                rows[-1][f"{mode}_{mhz}"] = sum(t is not None for t in result)
    aggregate = {}
    for key in rows[0]:
        if key == "name":
            continue
        aggregate[key] = dict(on_time=sum(r[key] for r in rows),
                              rtl_better=sum(r["rtl"] > r[key] for r in rows),
                              rtl_worse=sum(r["rtl"] < r[key] for r in rows))
        print(key, aggregate[key])
    paired = paired_branches()
    extra = holdout()
    slow = slow_pair_comparison(directory)
    for cohort, metrics in extra.items():
        print(cohort, metrics["completed"])
    print("pin pairs", slow)
    (directory / "queue-models.json").write_text(
        json.dumps(dict(total=aggregate, workloads=rows, paired=paired, holdout=extra,
                        slow_pairs=slow), indent=2) + "\n")
    print("paired configurations per frequency", Counter(p["mhz"] for p in paired))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    compare(parser.parse_args().directory)

"""One-step reservations. Time unit for model inputs is 50 ns, encoder counts unwrapped."""
from itertools import groupby
import random
from scheduler_workloads import case, workloads, task, MASK

DONE, EXPIRED, BLOCKED, CONFLICT, SKIPPED = 3, 4, 5, 6, 7


def suite():
    for sample in workloads():
        yield "prior", sample, 10
    rng = random.Random(73165)
    for group in ("mixed", "paired", "changing", "sparse"):
        for index in range(250):
            step = rng.randint(6, 16)
            periods = [rng.randint(max(3, step//2), step*2) for _ in range(7)]
            widths = rng.sample(range(2, 3*step), 4)
            jobs = []
            if group in ("paired", "changing"):
                # Two flexible + two tight jobs. A free gap can fit some, not all.
                for lane in (0, 1):
                    jobs.append(task(lane, 1, 4, widths[2*lane]))
                    jobs.append(task(lane, 2, 2, widths[2*lane+1], rng.random() < .25))
                if group == "paired":
                    periods = [step]*7
            elif group == "sparse":
                jobs = [task(i%2, i+1, i+1, i+2) for i in range(4)]
            else:
                for width in widths:
                    start = rng.randrange(1,5)
                    jobs.append(task(rng.randrange(2), start, start+rng.randrange(4),
                                     width, rng.random() < .2))
            ready = rng.choice([0, None, rng.randint(1, sum(periods))])
            yield group, case(f"{group}_{index:03}", jobs, periods, ready,
                              base=MASK-1 if index%11 == 0 else 0), step


def rescale(sample, factor):
    name, jobs, positions, ready, base = sample
    return (name, [(*j[:3],j[3]*factor,j[4]) for j in jobs],
            [p for p in positions for _ in range(factor)],
            None if ready is None else ready*factor, base)


def explain(sample, seed, policy, links=None):
    """Independent discrete reference for already loaded jobs and conditional edges."""
    name, jobs, positions, ready, base = sample
    links = dict(links or {})
    starts = [None]*len(jobs)
    status = [None]*len(jobs)
    falling = [None]*len(jobs)
    busy_until = [0,0]
    blocked = set()
    span = 0
    previous_edge = 0
    for tick, pos in enumerate(positions):
        moved = tick == 0 or pos != positions[tick-1]
        threshold = span if policy == 7 and span else seed
        if moved:
            span = min(65535, tick - previous_edge)
            previous_edge = tick
        valid = ready is not None and tick >= ready
        prior = status[:]
        pool = [[],[]]
        tight = [False,False]
        two_away = [False,False]
        for i,(lane,target,last,width,gated) in enumerate(jobs):
            if falling[i] == tick:
                status[i] = DONE
            if starts[i] is not None or status[i] is not None:
                continue
            enabled = True
            if i in links:
                parent, failure = links[i]
                source = prior[parent]
                enabled = source in (EXPIRED,CONFLICT) if failure else source == DONE
                if source is not None and not enabled:
                    status[i] = SKIPPED
                    continue
            if pos > last:
                status[i] = CONFLICT if i in blocked else EXPIRED
            elif enabled and (not gated or valid):
                if target == last == pos+1:
                    tight[lane] = True
                if target == last == pos+2:
                    two_away[lane] = True
                if target <= pos:
                    pool[lane].append(i)
        for lane in (0,1):
            candidates = []
            for i in pool[lane]:
                blocked.add(i)
                if (policy == 9 and seed and tick-previous_edge < 2*seed and
                    jobs[i][1]!=jobs[i][2] and ((tight[lane] and jobs[i][3]>=seed)
                    or (two_away[lane] and jobs[i][3]>=2*seed))):
                    continue
                if (5 <= policy <= 8 and seed and tight[lane] and tick-previous_edge < 2*seed
                    and jobs[i][2] > pos+1 and (policy == 5 or jobs[i][3] >= threshold)):
                    continue
                candidates.append(i)
            if not candidates or tick < busy_until[lane]:
                continue
            i = min(candidates,key=lambda i: (jobs[i][2],jobs[i][3],i))
            if seed and (policy == 8 or (policy == 9 and jobs[i][1] != jobs[i][2])):
                shorter = [j for j in candidates if jobs[j][2] == jobs[i][2]+1
                           and jobs[j][3]+seed <= jobs[i][3]]
                if shorter:
                    i = min(shorter,key=lambda j: (jobs[j][3],j))
            starts[i] = tick
            falling[i] = tick + jobs[i][3]
            busy_until[lane] = falling[i]+1
    assert all(s is not None for s in status), (name,status)
    return starts,status


def eligible_count(sample):
    _,jobs,positions,ready,_ = sample
    return sum(not gated or (ready is not None and ready < len(positions)
                             and positions[ready] <= last) for _,_,last,_,gated in jobs)


def validation():
    """Independent stress mix. No constructed reservation pairs."""
    rng = random.Random(202612125)
    for group in ("stagger", "burst", "gated", "one_lane"):
        for i in range(250):
            step = rng.randint(6, 16)
            periods = [rng.randint((step+1)//2, 3*step//2) for _ in range(7)]
            jobs = []
            for j,width in enumerate(rng.sample(range(2,36),4)):
                target = rng.randint(1, 2 if group=="burst" else 4)
                output = 0 if group=="one_lane" else rng.randrange(2)
                jobs.append(task(output,target,target+rng.randrange(4),width,
                                 group=="gated" and rng.choice((False,True))))
            ready = rng.choice([None,rng.randrange(sum(periods))]) if group=="gated" else None
            yield group, case(f"{group}_{i:03}",jobs,periods,ready,
                              base=MASK-1 if i%7==0 else 0), step

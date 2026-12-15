"""Compare RTL against optimized queue models and a counterfactual equal-policy PIO.

All decisions use currently visible inputs. The nominal planner knows the
configured encoder interval and the descriptors but assumes ready at time zero.
One unit here is 1/6 ns. No descriptor feeding or CPU cost for any PIO model.
"""
import argparse
import csv
import json
from itertools import permutations
from pathlib import Path
from advance_workloads import suite, validation, eligible_count
from compare_queue_models import service


def planned_order(tasks, step, mhz):
    """Exhaustive per-lane FIFO order, optimized for nominal motion. No future signal use."""
    edges = {p:(p-1)*step*300 for p in range(1,10)}
    result = []
    for lane in range(2):
        ids = [i for i,job in enumerate(tasks) if job[0] == lane]
        def cost(order):
            times = service(tasks,None,0,mhz,"fifo",order,edges=edges)
            valid = [t for t in times if t is not None]
            return -len(valid),sum(valid),tuple((tasks[i][2],tasks[i][3],i) for i in order)
        result.extend(min(permutations(ids),key=cost))
    return result


def reserve(sample, step, mhz, phase=0, bypass=False, boundaries=None, protect=False):
    """Independent event-driven reservation reference. No access to future readiness."""
    _,tasks,pos,ready,_ = sample
    clock = 6000 // mhz
    edges = boundaries or {p:i*300 for i,p in reversed(list(enumerate(pos)))}
    times = [None]*len(tasks)
    for lane in (0,1):
        until = 0
        left = [i for i,t in enumerate(tasks) if t[0]==lane]
        for p in range(1,max(edges)):
            if not left:
                break
            t0,t1 = edges[p],edges[p+1]
            left = [i for i in left if p <= tasks[i][2]]
            # Only boundaries where local eligibility, pulse occupancy or guard changes.
            now = max(until,t0)
            while left and now<t1:
                now = phase + ((now-phase+clock-1)//clock)*clock
                if now >= t1:
                    break
                visible = [i for i in left if not tasks[i][4] or
                           (ready is not None and now>=300*ready)]
                imminent = any(tasks[i][1]==tasks[i][2]==p+1 for i in visible)
                if protect:
                    ahead = min([tasks[j][1]-p for j in visible
                                 if tasks[j][1] == tasks[j][2] and p < tasks[j][1] <= p+2] or [0])
                    candidates = [i for i in visible if tasks[i][1]<=p and not
                                  (step and ahead and now-t0 < 600*step and
                                   tasks[i][1]!=tasks[i][2] and tasks[i][3]>=step*ahead)]
                else:
                    candidates = [i for i in visible if tasks[i][1]<=p and not
                              (step and imminent and now-t0 < 600*step and
                               tasks[i][2]>p+1 and tasks[i][3]>=step)]
                if not candidates:
                    events = [t1,t0+600*step]
                    if ready is not None:
                        events.append(ready*300)
                    now = min(t for t in events if t>now)
                    continue
                i = min(candidates,key=lambda j:(tasks[j][2],tasks[j][3],j))
                if bypass and step and (not protect or tasks[i][1]!=tasks[i][2]):
                    alt=[j for j in candidates if tasks[j][2]==tasks[i][2]+1
                         and tasks[j][3]+step<=tasks[i][3]]
                    if alt:
                        i=min(alt,key=lambda j:(tasks[j][3],j))
                left.remove(i)
                times[i] = now
                now += ((tasks[i][3]*300+clock-1)//clock+1)*clock
                until = now
    return times


def main(directory, independent):
    traces = {p:json.loads((directory/f"policy-{p}.json").read_text()) for p in (3,5,6,7,8,9)}
    rows = []
    workloads = validation if independent else suite
    for index,(group,sample,step) in enumerate(workloads()):
        name, jobs, positions, ready, _ = sample
        count = eligible_count(sample)
        row = dict(group=group,name=name,submitted=len(jobs),eligible=count)
        tight=[i for i,(_,start,end,_,gated) in enumerate(jobs)
               if start==end and (not gated or (ready is not None and positions[ready]<=end))]
        row["tight"] = len(tight)
        def record(key,times):
            row[key] = count-sum(t is not None for t in times)
            row["tight_"+key] = sum(times[i] is None for i in tight)
        for p,trace in traces.items():
            x = trace[index]
            assert x["name"] == name and x["eligible"] == count
            record(f"rtl{p}", x["starts"])
            assert row[f"rtl{p}"] == count-x["done"]
        assert reserve(sample,step,40) == [None if t is None else t*150 for t in traces[6][index]["starts"]]
        assert reserve(sample,step,40,bypass=True) == [None if t is None else t*150 for t in traces[8][index]["starts"]]
        assert reserve(sample,step,40,bypass=True,protect=True) == [None if t is None else t*150 for t in traces[9][index]["starts"]]
        for mhz in (120,150):
            record(f"protect{mhz}", reserve(sample,step,mhz,bypass=True,protect=True))
            record(f"bypass{mhz}", reserve(sample,step,mhz,bypass=True))
            for mode in ("deadline","split","split_position","all","plan","reserve"):
                if mode == "reserve":
                    times = reserve(sample,step,mhz)
                else:
                    order = planned_order(jobs,step,mhz) if mode == "plan" else None
                    times = service(jobs,positions,ready,mhz,mode,order=order)
                record(f"{mode}{mhz}", times)
        for pct in (50,75,100,125,150,200):
            pred = max(1,(step*pct+50)//100)
            times = reserve(sample,pred,40)
            row[f"seed{pct}"] = count-sum(t is not None for t in times)
        assert all(v>=0 for k,v in row.items() if k not in ("group","name"))
        rows.append(row)
    with (directory/"comparisons.csv").open("w") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    results = {}
    modes = [k for k in rows[0] if k.startswith(("rtl","split","deadline","plan","all","reserve","protect","bypass","seed"))]
    for group in [*dict.fromkeys(row["group"] for row in rows), "aggregate"]:
        cases = [r for r in rows if group=="aggregate" or r["group"]==group]
        totals = {k:sum(r[k] for r in cases) for k in list(rows[0])[2:]}
        results[group] = dict(cases=len(cases), totals=totals,
                              rtl6_wins={k:sum(r["rtl6"]<r[k] for r in cases) for k in modes},
                              rtl6_losses={k:sum(r["rtl6"]>r[k] for r in cases) for k in modes})
        print(group,totals)
    (directory/"totals.json").write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    parser.add_argument("--validation",action="store_true")
    args=parser.parse_args()
    main(args.out,args.validation)

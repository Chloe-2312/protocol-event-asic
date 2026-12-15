"""Fresh, longer-time-scale workload. Model-only, not a physical benchmark."""
from collections import Counter
import json
from pathlib import Path
import random
import sys

from compare_advance import reserve
from compare_queue_models import service
from scheduler_workloads import task


def replay(seed):
    rng = random.Random(seed)
    result = {}
    for cohort in ("spaced", "burst", "conditional", "one_lane"):
        counts = Counter()
        for _ in range(2500):
            step = rng.randint(20, 200)
            periods = [rng.randint((step+1)//2, 3*step//2)*20 for _ in range(7)]
            edges = {i+1:sum(periods[:i])*300 for i in range(8)}
            ready = rng.choice((None, rng.randrange(sum(periods)))) if cohort == "conditional" else None
            jobs = []
            for i in range(4):
                target = i+1 if cohort == "spaced" else rng.randint(1,2 if cohort == "burst" else 4)
                lane = 0 if cohort == "one_lane" else rng.randrange(2)
                width = rng.randint(2,15 if cohort == "spaced" else 150)*20
                jobs.append(task(lane,target,target+rng.randrange(4),width,
                                 cohort == "conditional" and rng.choice((True,False))))
            sample = ("holdout",jobs,None,ready,0)
            outcomes = {k:service(jobs,None,ready,mhz,mode,edges=edges)
                        for k,mhz,mode in (("edf40",40,"all"), ("split120",120,"split"),
                                           ("deadline120",120,"deadline"))}
            for mhz in (40,120):
                outcomes[f"protect{mhz}"] = reserve(sample,step*20,mhz,bypass=True,boundaries=edges,protect=True)
                for name,better in (("reserve",False), ("bypass",True)):
                    outcomes[f"{name}{mhz}"] = reserve(sample,step*20,mhz,bypass=better,boundaries=edges)
            for i,(_,start,last,width,gated) in enumerate(jobs):
                counts["submitted"] += 1
                if gated and (ready is None or ready*300>=edges[last+1]):
                    assert all(x[i] is None for x in outcomes.values())
                    continue
                counts["eligible"]+=1
                counts["tight"]+=int(start==last)
                for k,row in outcomes.items():
                    counts[k]+=int(row[i] is None)
                    counts["tight_"+k]+=int(row[i] is None and start==last)
                    if row[i] is not None:
                        assert edges[start]<=row[i]<edges[last+1] and (not gated or row[i]>=ready*300)
        result[cohort]=counts
    result["aggregate"] = {k:sum(row[k] for row in result.values()) for k in counts}
    return result


if __name__=="__main__":
    seed = int(sys.argv[2]) if len(sys.argv)>2 else 27182818
    results=replay(seed)
    (Path(sys.argv[1])/f"holdout-{seed}.json").write_text(json.dumps(results,indent=2)+"\n")
    for name,counts in results.items():
        print(name,dict(counts))

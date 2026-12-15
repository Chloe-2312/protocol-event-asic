"""Mixed encoder and action durations. Compare raw WAIT with a captured edge."""
import json
from pathlib import Path
import sys
from pioemu import State, emulate
from pio_branch_replay import PROGRAM

# PC 2 enters a 54-cycle A pulse without a separate dispatch jump.
# Side-set remains high across four instructions, then falls at PC 8.
SINGLE = PROGRAM[:] + [0xbf42,0x1508]
SINGLE[2] = 0x1f07   # jmp 7 side 1 [15]
SINGLE[7] = 0x1f15   # jmp 21 side 1 [15]
LATCHED = SINGLE.copy()
LATCHED[8] = 0x2087  # wait 1 gpio 7
# Capture the second edge and drive a sticky bit on a spare output.
# State machines run separately. The model delivers this bit after two clocks.
CAPTURE = [0x2080,0x2000,0x2080,0xe001,0x0004]


def simulate(high,lead,latched):
    def inputs(state: State):
        now=state.clock-2
        enc=any(3*t<=now<3*(t+high) for t in (0,64,104))
        ready=lead is not None and now>=3*(64-lead)
        return int(enc)+2*int(ready)
    stop=lambda _,s:s.clock>=144*3
    transition=None
    if latched:
        capture=emulate(CAPTURE,initial_state=State(pin_directions=128),set_base=7,set_count=1,
                        input_source=inputs,stop_when=stop)
        transition=next(before.clock for before,after in capture if after.pin_values&128)
    def pins(state: State):
        flag=transition is not None and state.clock>=transition+2
        return inputs(state)+128*int(flag)
    sm=emulate(LATCHED if latched else SINGLE,initial_state=State(program_counter=4,pin_directions=96),
               set_base=6,set_count=1,side_set_base=5,side_set_count=1,input_source=pins,stop_when=stop)
    events=[[],[]]
    for before,after in sm:
        for lane in (0,1):
            if (before.pin_values^after.pin_values) & (32<<lane):
                events[lane].append(before.clock)
    return events


def score(lead,events):
    windows=[[(64-lead,64,18),(104,144,3)],[(64,104,6)]] if lead else [[],[(64,104,8)]]
    hits=0
    for lane,edges in enumerate(events):
        assert len(edges)%2==0 and len(edges)<=len(windows[lane])*2
        for (lo,hi,width),start,end in zip(windows[lane],edges[::2],edges[1::2]):
            assert end-start==3*width
            hits+=int(3*lo<=start<3*hi)
    if lead and events[1]:
        assert events[1][0]>=events[0][1]
    return (3 if lead else 1)-hits


def main(out):
    rows=json.loads((out/"overlap.json").read_text())
    for row in rows:
        lead=row["lead"]
        row["required"]=3 if lead else 1
        row["asic_misses"]=score(lead,[[3*t for t in lane] for lane in row["edges"]])
        for mode in ("single","captured"):
            edges=simulate(row["high"],lead,mode=="captured")
            row[mode+"_edges"]=edges
            row[mode+"_misses"]=score(lead,edges)
    (out/"pio-overlap.json").write_text(json.dumps(rows,indent=2)+"\n")
    for width in (2,4,8,None):
        print(width,{key:sum(row[key] for row in rows if not width or row["high"]==width)
                     for key in ("required","asic_misses","single_misses","captured_misses")})


if __name__=="__main__":
    main(Path(sys.argv[1]))

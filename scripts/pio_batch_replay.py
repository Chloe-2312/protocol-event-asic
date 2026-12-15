"""A looping single-SM alternative with an ideal DMA consumer and fixed branch widths."""
from pio_branch_replay import PROGRAM
from pioemu import State, emulate
import sys
import json
from pathlib import Path

LOOP = PROGRAM[:15] + [
    0xe021,  # 15: set x,1            ; success marker
    0x0017,  # 16: jmp 23
    0xef01,  # 17: set pins,1 [15]    ; failure path
    0xa742,  # 18: nop [7]
    0xe000,  # 19: set pins,0
    0x2000,  # 20: wait 0 gpio 0
    0x2080,  # 21: wait 1 gpio 0      ; third position
    0xe020,  # 22: set x,0
    0xa0c1,  # 23: mov isr,x
    0x8020,  # 24: push block
    0x2000,  # 25: wait 0 gpio 0
    0x2080,  # 26: wait 1 gpio 0      ; fourth position
    0x2000,  # 27: wait 0 gpio 0
    0x0004,  # 28: jmp 4
]
LOOP[1] = LOOP[3] = 0x0011  # 01 and 11 branch to failure


def run(directory, count):
    manual,auto=json.loads((directory/f"batch{count}.json").read_text())
    assert manual["edges"]==auto["edges"]
    branch=(1,0,1,1,0,0,1,0)[:count]
    samples=[]
    starts=[]
    for i,ok in enumerate(branch):
        samples.extend([2*ok]*5)
        starts.append(len(samples))
        intervals=[40,64,80,96] if i%2==0 else [96,80,64,40]
        for clocks in intervals:
            samples.extend([2*ok+1]*4+[2*ok]*(clocks-4))
    def gpio(s: State):
        t=(s.clock-2)//3
        return samples[t] if t>=0 else 0
    sm=emulate(LOOP,initial_state=State(program_counter=4,pin_directions=96),
               set_base=6,set_count=1,side_set_base=5,side_set_count=1,
               input_source=gpio,stop_when=lambda _,s:s.clock>=len(samples)*3)
    events=[[],[]]
    markers=[]
    for before,after in sm:
        if after.receive_fifo:
            markers.append(after.receive_fifo.popleft())  # ideal immediate DMA drain
        for lane in (0,1):
            if (before.pin_values^after.pin_values) & (32<<lane):
                events[lane].append(before.clock)
    assert markers==list(branch), markers
    outcomes=[]
    for i,start in enumerate(starts):
        observed = [[t-3*start for t in lane if 3*start<=t<3*(start+280)] for lane in events]
        steps=[40,64,80,96] if i%2==0 else [96,80,64,40]
        windows=[[0,2] if branch[i] else [], [1]]
        for lane,indices in enumerate(windows):
            for edges,scale in ((auto["edges"][i][lane],3),(observed[lane],1)):
                assert len(edges)==2*len(indices)
                for j,index in enumerate(indices):
                    rise,fall=edges[2*j:2*j+2]
                    assert 3*sum(steps[:index]) <= rise*scale < 3*sum(steps[:index+1])
                    assert (fall-rise)*scale==[12,18 if branch[i] else 24,9][index]
        outcomes.append(observed)
    return dict(batches=count,pio_words=len(LOOP),pushto_dma=markers,
                pio_cpu_dispatches=0,asic_live_frames=auto["live"],
                asic_all_frames=auto["frames"],manual_all_frames=manual["frames"],
                pio_edges=outcomes,valid_pulses=sum(len(lane)//2 for lane in events))


if __name__=='__main__':
    out=Path(sys.argv[1])
    result=[run(out,n) for n in (4,8)]
    (out/"pio-batches.json").write_text(json.dumps(result,indent=2)+"\n")
    for r in result:
        print({k:v for k,v in r.items() if k!="pio_edges"})

"""One PIO SM for a fixed four-record conditional DAG. Requires rp2040-pio-emulator 0.88.0.
Only PIO v0 instructions are used. GPIO 0 encoder, 1 ready, 2..4 tied low,
5 side-set A, 6 SET B. PC starts at 4. Delays and pulses at 120 MHz.
"""
import json
from pathlib import Path
import sys
from pioemu import State, emulate

# One mandatory side-set bit leaves four bits of delay.
# MOV PC,PINS dispatches on the two sampled inputs in a single instruction.
PROGRAM = [
    0xa0a0,  #  0: mov pc, pins        ; 00 repeats, 01/11 expired, 10 success
    0x0010,  #  1: jmp 16
    0x0007,  #  2: jmp 7
    0x0010,  #  3: jmp 16
    0x2080,  #  4: wait 1 gpio 0
    0x2000,  #  5: wait 0 gpio 0
    0x0000,  #  6: jmp 0
    0xbb42,  #  7: nop side 1 [11]    ; A 100 ns
    0x2080,  #  8: wait 1 gpio 0 side 0
    0xef01,  #  9: set pins 1 [15]    ; B 150 ns
    0xa142,  # 10: nop [1]
    0xe000,  # 11: set pins 0
    0x2000,  # 12: wait 0 gpio 0
    0x2080,  # 13: wait 1 gpio 0
    0xb842,  # 14: nop side 1 [8]     ; follow-up 75 ns
    0x0014,  # 15: jmp 20 side 0
    0xef01,  # 16: set pins 1 [15]    ; fallback 200 ns
    0xa742,  # 17: nop [7]
    0xe000,  # 18: set pins 0
    0x0013,  # 19: jmp 19
    0x0014,  # 20: jmp 20
]


def compare(row):
    p,q,ready = row["first"],row["second"],row["ready"]
    edges = [[],[]]
    def pins(state: State):
        now = state.clock-2  # Two input synchronization clocks.
        high = any(start*3 <= now < (start+4)*3 for start in (0,p,p+q))
        return int(high) + 2*int(ready is not None and now>=ready*3)

    sm=emulate(PROGRAM, initial_state=State(program_counter=4,pin_directions=96),
               set_base=6,set_count=1,side_set_base=5,side_set_count=1,
               input_source=pins,stop_when=lambda _,s:s.clock>=(p+q+24)*3)
    for before,after in sm:
        for lane in (0,1):
            if (before.pin_values^after.pin_values) & (32<<lane):
                edges[lane].append(before.clock)
    expected = ready is not None and ready < p
    expected_widths = [[12,9],[18]] if expected else [[],[24]]
    expected_windows = [[(ready,p),(p+q,p+q+24)],[(p,p+q)]] if expected else [[],[(p,p+q)]]
    def score(values, scale):
        hits=wrong=0
        for lane,events in enumerate(values):
            assert len(events)%2==0
            for j,(rise,fall) in enumerate(zip(events[::2],events[1::2])):
                if j>=len(expected_widths[lane]):
                    wrong+=1
                    continue
                lo,hi=expected_windows[lane][j]
                good = lo*3 <= rise*scale < hi*3 and (fall-rise)*scale == expected_widths[lane][j]
                hits+=int(good)
                wrong+=int(not good)
        return hits,wrong
    required=sum(map(len,expected_widths))
    asic=score(row['edges'],3)
    # Score actual external windows, even if hardware recorded a valid launch.
    pio=score(edges,1)
    return dict(first=p,second=q,ready=ready,required=required,asic=asic[0],pio=pio[0],
                asic_wrong=asic[1],pio_wrong=pio[1],pio_edges=edges,asic_edges=row['edges'],
                asic_runtime_frames=row["runtime_frames"],pio_runtime_cpu_calls=0)


if __name__=='__main__':
    out=Path(sys.argv[1])
    cases=[compare(r) for r in json.loads((out/"branches.json").read_text())]
    print(len(cases),{k:sum(r[k] for r in cases) for k in
          ("required","asic","pio","asic_wrong","pio_wrong","asic_runtime_frames","pio_runtime_cpu_calls")})
    for c in cases:
        if c["asic_wrong"] or c["pio"]!=c['required'] or c['pio_wrong']:
            print(c)
    (out/"pio-branch.json").write_text(json.dumps(cases,indent=2)+"\n")

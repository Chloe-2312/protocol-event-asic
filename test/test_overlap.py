"""A partially overlapping pulse and an encoder edge, recorded at ASIC pins."""
import json
import os
from pathlib import Path

import cocotb
from test_chain_pins import TraceBoard
from test_event import OK
from event_host import task_packets


@cocotb.test()
async def overlap(dut):
    cases=[]
    for high in (2,4,8):
        for lead in (None,3,5,8,12,16,20,24,32):
            b=TraceBoard(dut)
            await b.initialize()
            # A lasts 450 ns. Its successor must wait for both A and position 2.
            recipe=[(1,18,0,True,None,False), (2,6,1,False,0,False),
                    (2,8,1,False,0,True),(3,3,0,False,1,False)]
            commands=[]
            for i,(pos,width,lane,gate,parent,failure) in enumerate(recipe):
                commands+=task_packets(i,i+1,pos,pos,width,lane,gate,packed=True,
                                       parent=parent,on_failure=failure)
            await b.send(commands,OK)
            t0=b.cycle+1
            frames=b.frames
            for t in range(144):
                if t in (0,64,104):
                    await b.set_pin(1,True,0)
                if t-high in (0,64,104):
                    await b.set_pin(1,False,0)
                if lead and t==64-lead:
                    await b.set_pin(5,True,0)
                await b.cycles()
            assert b.frames==frames
            edges=[[t-t0 for t,_,_ in events] for events in b.edges]
            states=await b.states()
            assert states==([3,3,7,3] if lead else [4,7,3,7])
            assert edges[0]==([66-lead,84-lead,106,109] if lead else [])
            start=max(66,85-lead) if lead else 67
            assert edges[1]==[start,start+(6 if lead else 8)]
            cases.append(dict(high=high,lead=lead,edges=edges,states=states))
    Path(os.environ.get("OVERLAP_TRACE", "overlap-trace.json")).write_text(json.dumps(cases,indent=2)+"\n")

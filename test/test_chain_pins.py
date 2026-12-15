"""SPI-loaded branch and reservation tests. Times in 40 MHz chip clocks."""
import json
import os
from pathlib import Path
import cocotb
from test_event import Board, OK, BAD_ARGUMENT, BUSY, SLOT_OCCUPIED
from event_host import task_packets
from forg_loader import packet


class TraceBoard(Board):
    def __init__(self, dut):
        super().__init__(dut,clock_half_ps=12_500)
        self.frames = 0

    async def frame(self,*args,**kwargs):
        self.frames += 1
        return await super().frame(*args,**kwargs)

    async def post(self,slot,pos,last,width,lane,parent=None,fail=False,ready=False,result=OK):
        req = task_packets(slot,slot+1,pos,last,width,lane,ready,packed=True,
                           parent=parent,on_failure=fail)
        await self.send(req,result)

    async def states(self):
        value = await self.command(0x26)
        return [(value >> (i*3)) & 7 for i in range(4)]


@cocotb.test()
async def reserve_and_release(dut):
    for threshold in (0,16):
        b=TraceBoard(dut)
        await b.initialize()
        assert await b.command(0x25,0,threshold)==OK
        await b.post(0,1,4,40,0)
        await b.post(1,2,2,4,0)
        assert await b.command(0x25,0,10)==BUSY
        start=b.cycle+1
        for _ in range(6):
            await b.step()
            await b.cycles(8)
        edges=[x-start for x,_,_ in b.edges[0]]
        assert edges == ([18,22,23,63] if threshold else [2,42])
        assert await b.states()==([3,3,0,0] if threshold else [3,6,0,0])


@cocotb.test()
async def invalid_links_and_safe_reuse(dut):
    b=TraceBoard(dut)
    await b.initialize()
    await b.post(1,1,2,3,0,parent=0,result=BAD_ARGUMENT)
    assert await b.command(0x21,0)==BAD_ARGUMENT  # The staged record references itself.
    await b.post(0,1,1,4,0)
    await b.post(1,3,3,4,1,parent=0)
    await b.post(2,3,3,5,1,parent=0,fail=True)
    await b.post(3,3,3,7,0,parent=2,fail=True)
    await b.step()
    await b.cycles(10)
    assert await b.states()==[3,1,7,7]
    assert await b.command(0x23,0)==OK
    await b.post(0,2,2,4,0,ready=True)
    await b.step(3)
    assert await b.states()==[4,3,7,7]
    assert len(b.edges[1])==2 and b.edges[1][1][0]-b.edges[1][0][0]==4
    for slot in (0,1,2,3):
        assert await b.command(0x23,slot)==OK
    assert await b.states()==[0,0,0,0]


@cocotb.test()
async def branch_histories(dut):
    cases=[]
    for first,second in ((40,64),(64,40),(100,100),(128,64)):
        for ready in (None,0,first//2,first-1,first,first+2):
            b=TraceBoard(dut)
            await b.initialize()
            await b.post(0,1,1,4,0,ready=True)
            await b.post(1,2,2,6,1,parent=0)
            await b.post(2,2,2,8,1,parent=0,fail=True)
            await b.post(3,3,3,3,0,parent=1)
            start=b.cycle+1
            setup=b.frames
            changes={0,first,first+second}
            for t in range(first+second+24):
                if t in changes:
                    await b.set_pin(1,True,0)
                if t-4 in changes:
                    await b.set_pin(1,False,0)
                if t==ready:
                    await b.set_pin(5,True,0)
                await b.cycles()
            runtime=b.frames-setup
            states=await b.states()
            ok=ready is not None and ready<first
            assert states == ([3,3,7,3] if ok else [4,7,3,7])
            edges=[[x-start for x,_,_ in lane] for lane in b.edges]
            assert edges[0]==([ready+2,ready+6,first+second+2,first+second+5] if ok else [])
            expected_start=max(first+2,ready+7) if ok else first+3
            assert edges[1]==[expected_start,expected_start+(6 if ok else 8)]
            assert runtime==0
            cases.append(dict(first=first,second=second,ready=ready,edges=edges,states=states,
                              setup_frames=setup,runtime_frames=runtime,read_frames=b.frames-setup))
    Path(os.environ.get('BRANCH_TRACE', 'branch-trace.json')).write_text(json.dumps(cases,indent=2)+"\n")

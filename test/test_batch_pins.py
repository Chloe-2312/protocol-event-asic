"""Count SPI traffic over identical four-record recipes, including result consumption."""
import json
import os
from pathlib import Path
import cocotb
from test_chain_pins import TraceBoard
from test_event import BAD_ARGUMENT, BUSY, OK
from event_host import task_packets
from forg_loader import packet

PATTERNS = (True,False,True,True,False,False,True,False)


def recipe(base):
    result = []
    for i,(pos,width,lane,ready,parent,failure) in enumerate([
            (1,4,0,True,None,False),(2,6,1,False,0,False),
            (2,8,1,False,0,True),(3,3,0,False,1,False)]):
        result.extend(task_packets(i,i+1,base+pos,base+pos,width,lane,ready,
                                   parent=parent,on_failure=failure,packed=True))
    return result


def expected(ok):
    return sum(code<<(3*i) for i,code in enumerate([3,3,7,3] if ok else [4,7,3,7]))


async def exchange(board,frames):
    values=[]
    for f in [*frames,packet(0)]:
        values.append(await board.frame(f))
    return values[1:]


async def motion(b,index,ok):
    await b.set_pin(5,ok)
    t0=b.cycle+1
    lengths=[len(e) for e in b.edges]
    steps=[40,64,80,96] if index%2==0 else [96,80,64,40]
    for period in steps:
        await b.step()
        await b.cycles(period-8)
    offsets=[[t-t0 for t,_,_ in e[n:]] for e,n in zip(b.edges,lengths)]
    c=steps[0]+steps[1]
    assert offsets==([[2,6,c+2,c+5],[steps[0]+2,steps[0]+8]] if ok else
                     [[],[steps[0]+3,steps[0]+11]]), (index,offsets)
    return offsets


async def compare(dut,count,automatic):
    b=TraceBoard(dut)
    await b.initialize()
    histories=[]
    releases=[packet(0x23,i) for i in range(4)]
    if automatic:
        await b.send(recipe(0))
        assert await b.command(0x27,count,4)==OK
    for i,ok in enumerate(PATTERNS[:count]):
        if not automatic:
            await b.send(recipe(4*i))
        if i==0:
            setup=b.frames
        histories.append(await motion(b,i,ok))
        if i==count-1:
            end=b.frames
        if not automatic:
            assert await exchange(b,[packet(0x26),*releases])==[expected(ok)]+[OK]*4
    if automatic:
        values=await exchange(b,[packet(0x28,i) for i in range(count)])
        assert values == [(count<<16)|(count<<12)|expected(ok) for ok in PATTERNS[:count]]
        assert await exchange(b,[packet(0x2a),*releases])==[OK]*5
    total=b.frames
    assert await b.states()==[0]*4
    return dict(automatic=automatic,batches=count,frames=total,setup=setup,live=end-setup,
                after=total-end,edges=histories)


@cocotb.test()
async def compare_rearming(dut):
    depth=int(os.environ.get("TEST_DEPTH", "4"))
    rows=[await compare(dut,depth,x) for x in (False,True)]
    assert rows[0]["edges"]==rows[1]["edges"]
    assert rows[1]["live"]==0
    Path(os.environ.get("BATCH_TRACE", "batch-trace.json")).write_text(json.dumps(rows,indent=2)+"\n")
    dut._log.info("Frames without/with batch: %s", [row["frames"] for row in rows])


@cocotb.test()
async def history_and_interlocks(dut):
    b=TraceBoard(dut)
    await b.initialize()
    depth=int(os.environ.get("TEST_DEPTH", "4"))
    assert await b.command(0x27,2,4)==BAD_ARGUMENT
    await b.send(recipe(0))
    for count,pitch in ((1,4),(depth+1,4),(2,0)):
        assert await b.command(0x27,count,pitch)==BAD_ARGUMENT
    assert await b.command(0x27,2,4)==OK
    await motion(b,0,True)
    assert await b.command(0x28)==(1<<20)|(2<<16)|(1<<12)|expected(True)
    assert await b.command(0x29,1,0)==BAD_ARGUMENT
    assert await b.command(0x2a)==BUSY
    assert await b.command(0x27,2,4)==BUSY
    await motion(b,1,False)
    assert await b.command(0x23,0)==BAD_ARGUMENT
    for i,positions in enumerate(((1,2,0,3),(0,0,6,0))):
        for slot,position in enumerate(positions):
            assert await b.command(0x29,i,slot)==position
    assert await b.command(0x2a)==OK
    assert await b.command(0x29,0,1)==BAD_ARGUMENT
    assert await b.command(0x2a)==BAD_ARGUMENT

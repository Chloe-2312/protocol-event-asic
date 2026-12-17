"""Role one. The belt and the code reader never pause for the host."""
import json
from pathlib import Path
import cocotb
from test_event import Board, OK
from event_host import task_packets
from forg_firmware import assemble
import role_programs as rp

READER, CAMERA, PUSHER = 100, 200, 500


class Line(Board):
    belt = False

    def setup(self, boxes, speeds):
        self.boxes, self.speeds = boxes, speeds
        self.position = 0
        self.phase = 0
        self.step_at = {}
        self.part = 0
        self.wire = []
        self.frames = 0

    async def cycles(self, n=1):
        for _ in range(n):
            levels = self.inputs
            rx = 1
            if self.belt:
                period = next(p for limit, p in self.speeds if self.position < limit)
                self.phase += 1
                if self.phase >= period:
                    self.phase = 0
                    self.position += 1
                    self.step_at[self.position] = self.cycle + 1
                    for entry, text in self.boxes:
                        if self.position == entry:
                            self.part = 60
                        if self.position == entry + READER:
                            self.wire = [b for c in text for b in [0, *[c >> i & 1 for i in range(8)], 1] for _ in range(174)]
                levels |= 2 * (self.phase < 10 and self.position > 0)
                levels |= int(self.part > 0)
                self.part -= self.part > 0
                if self.wire:
                    rx = self.wire.pop(0)
            self.dut.ui_in.value = levels
            self.dut.uio_in.value = 0xfe | rx
            await super().cycles(1)

    async def frame(self, tx, **kw):
        self.frames += 1
        return await super().frame(tx, **kw)

    async def until(self, condition, limit=2_000_000):
        while not condition():
            await self.cycles()
            limit -= 1
            assert limit


@cocotb.test()
async def follow_box_a(dut):
    b = Line(dut)
    b.setup([(50, b"A07"), (300, b"B12")], [(320, 500), (520, 350), (10**9, 700)])
    await b.initialize()
    words = assemble("\n".join(rp.id_receiver()), depth=256, pad=False)
    await b.load(words)
    for i, v in enumerate((4_000_000).to_bytes(4, "little")):
        assert await b.command(0x15, i, v) == OK
    assert await b.command(0x14) == OK
    b.belt = True
    log = []
    events = []
    for slot_id, (entry, text) in zip((0xA07, 0xB12), b.boxes):
        await b.until(lambda: b.previous & 16)
        assert await b.command(0x30) == entry
        assert await b.command(0x32) == OK
        await b.send(task_packets(0, slot_id, entry + CAMERA, entry + CAMERA, 200, 0, packed=True))
        await b.until(lambda: not b.previous & 8)
        replies = [await b.command(0x16, r) for r in (1, 2, 3)]
        assert all(r >> 24 & 7 == 2 for r in replies)
        read = bytes(r & 255 for r in replies)
        assert read == text
        assert await b.command(0x14) == OK  # Listen for the next box.
        photos = 2 * (1 + len(log))
        await b.until(lambda: len(b.edges[0]) >= photos)
        assert await b.command(0x24, 0) == entry + CAMERA
        assert await b.command(0x23, 0) == OK
        log.append(dict(id=read.decode(), entry=entry, photo=entry + CAMERA))
        if text == b"A07":  # The simulated host finds a defect in this photo.
            await b.until(lambda: b.position >= entry + CAMERA + 20)
            order = b.position
            count = b.frames
            await b.send(task_packets(1, 0xA07, entry + PUSHER, entry + PUSHER, 400, 1, packed=True))
            events.append(dict(order_position=order, order_done=b.position, frames=b.frames - count))
    quiet = b.frames
    await b.until(lambda: b.position >= 300 + PUSHER + 40)
    assert b.frames == quiet
    assert await b.command(0x22, 1) == 0x30A07
    assert await b.command(0x24, 1) == 50 + PUSHER
    assert len(b.edges[0]) == 4 and len(b.edges[1]) == 2
    lags = []
    for (rise, _, busy), target in zip([b.edges[0][0], b.edges[0][2], b.edges[1][0]], (250, 500, 550)):
        lags.append(rise - b.step_at[target])
        assert busy, "The engine is listening for the next box"
    assert lags == [2, 2, 2]
    Path("line-trace.json").write_text(json.dumps(dict(words=len(words), boxes=log, order=events,
        pushed=[550], lags=lags, steps={str(k): v for k, v in b.step_at.items()},
        edges=b.edges), indent=1))
    dut._log.info("%s %s lags %s", log, events, lags)

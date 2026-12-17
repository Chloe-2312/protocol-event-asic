"""Role two. A chip plays the device, an identical chip is the controller."""
import json
from pathlib import Path
from types import SimpleNamespace
import cocotb
from cocotb.triggers import Timer
from test_event import Board, OK
from forg_firmware import assemble
import role_programs as rp


class Half(Board):
    async def cycles(self, n=1):
        await self.pair.tick(n)

    def observe(self):
        self.cycle += 1
        v = self.dut.uo_out.value
        assert v.is_resolvable
        v = int(v)
        for lane in (0, 1):
            if (v ^ self.previous) >> lane & 1:
                self.edges[lane].append((self.cycle, v >> lane & 1, bool(v & 8)))
        if (v ^ self.previous) & 8:
            self.busy_edges.append((self.cycle, v >> 3 & 1))
        self.previous = v


class Pair:
    def __init__(self, tb):
        self.tb = tb
        self.request = 0
        def half(x):
            h = Half(SimpleNamespace(rst_n=tb.rst_n, ena=tb.ena, ui_in=getattr(tb, "ui_"+x),
                     uo_out=getattr(tb, "uo_"+x), uio_in=getattr(tb, "uio_"+x),
                     uio_out=getattr(tb, "out_"+x), uio_oe=getattr(tb, "oe_"+x)))
            h.pair = self
            h.busy_edges = []
            return h
        self.device, self.controller = half("a"), half("b")
        self.line = 1
        self.falls = []

    async def tick(self, n=1):
        tb = self.tb
        for _ in range(n):
            tb.clk.value = 0
            await Timer(25, unit="ns")
            tb.clk.value = 1
            await Timer(25, unit="ns")
            self.device.observe()
            self.controller.observe()
            oe = int(tb.oe_a.value)
            line = int(tb.out_a.value) >> 1 & 1 if oe & 2 else 1  # Idle bias.
            if self.line and not line:
                self.falls.append(self.device.cycle)
            self.line = line
            tb.uio_a.value = 0xfe | self.request
            tb.uio_b.value = 0xfe | line


async def budget(board, clocks):
    for i, v in enumerate(clocks.to_bytes(4, "little")):
        assert await board.command(0x15, i, v) == OK


@cocotb.test()
async def rehearse_reader_faults(dut):
    p = Pair(dut)
    d, c = p.device, p.controller
    for x in (d, c):
        x.dut.uio_in.value = 0xfe
        x.dut.ui_in.value = 4
    await d.initialize()
    await c.load(assemble("\n".join(rp.id_receiver()), depth=256, pad=False))
    await budget(c, 20000)
    await budget(d, 80000)
    rows = []
    position = 0
    for name, src, status, want in [
            ("normal", rp.id_source(b"A07"), 2, b"A07"),
            ("wrong ID", rp.id_source(b"Z99"), 2, b"Z99"),
            ("broken frame", rp.id_source(b"A07", bad_stop=True), 3, None),
            ("late", rp.id_source(b"A07", late=100), 4, None),
            ("silent", rp.id_source(None), 4, None),
            ("normal again", rp.id_source(b"A07"), 2, b"A07")]:
        image = assemble("\n".join(src), depth=256, pad=False)
        p.request = 0
        await d.load(image)
        position += 1
        await c.submit(0, position, position, position, 200, 0)
        assert await d.command(0x14) == OK
        assert await c.command(0x14) == OK
        begin = c.busy_edges[-1][0]
        await p.tick(50)
        p.falls.clear()
        p.request = 1
        asked = c.cycle + 1
        await p.tick(1500)
        target = c.cycle + 1
        await c.step()
        while c.previous & 8:
            await p.tick()
        done = c.busy_edges[-1][0]
        replies = [await c.command(0x16, r) for r in (1, 2, 3)]
        assert all(r >> 24 & 7 == status for r in replies), (name, [hex(r) for r in replies])
        got = bytes(r & 255 for r in replies)
        assert want is None or got == want
        rise, fall = c.edges[0][-2:]
        assert rise[0] - target == 2 and fall[0] - rise[0] == 200 and rise[2]
        assert await c.command(0x23, 0) == OK
        while d.previous & 8:
            await p.tick()
        assert int(dut.oe_a.value) == 0
        rows.append(dict(case=name, device_words=len(image), status=status,
            received=got.decode("latin1") if want else None, first_start=p.falls[0] - asked if p.falls else None,
            controller_clocks=done - begin, camera_lag=rise[0] - target, asked=asked, begin=begin))
        dut._log.info("%s", rows[-1])
    Path("bench-trace.json").write_text(json.dumps(rows, indent=1))

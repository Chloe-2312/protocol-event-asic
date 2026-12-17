"""Two chips wired pin to pin, shared by the SPI and I2C target tests."""
from types import SimpleNamespace
from cocotb.triggers import Timer
from test_event import Board, OK
from forg_firmware import assemble

DONE, FAULT, TIMEOUT = 2, 3, 4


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
        self.previous = v


class Wires:
    """Eight wires with pull-ups. An external driver can replace the second chip."""

    def __init__(self, tb):
        self.tb = tb
        self.external = None
        self.bus = 0xff
        self.monitor = None

        def half(x):
            h = Half(SimpleNamespace(rst_n=tb.rst_n, ena=tb.ena, ui_in=getattr(tb, "ui_" + x),
                     uo_out=getattr(tb, "uo_" + x), uio_in=getattr(tb, "uio_" + x),
                     uio_out=getattr(tb, "out_" + x), uio_oe=getattr(tb, "oe_" + x)))
            h.pair = self
            return h
        self.target, self.controller = half("a"), half("b")

    async def tick(self, n=1):
        tb = self.tb
        for _ in range(n):
            tb.clk.value = 0
            await Timer(25, unit="ns")
            tb.clk.value = 1
            await Timer(25, unit="ns")
            self.target.observe()
            self.controller.observe()
            drivers = []
            for x in "ab":
                oe = getattr(tb, "oe_" + x).value
                drivers.append((int(oe), int(getattr(tb, "out_" + x).value) if int(oe) else 0)
                               if oe.is_resolvable else (0, 0))
            if self.external:
                drivers.append(self.external)
            bus, driven = 0xff, 0
            for oe, out in drivers:
                assert not driven & oe & (bus ^ out), "Two outputs fight"
                bus &= out | ~oe
                driven |= oe
            self.bus = bus & 0xff
            if self.monitor:
                self.monitor.see(self.bus)
            tb.uio_a.value = tb.uio_b.value = self.bus


async def prepare(dut):
    w = Wires(dut)
    for h in (w.target, w.controller):
        h.dut.uio_in.value = 0xff
        h.dut.ui_in.value = 4
    await w.target.initialize()
    return w


async def setup(board, code, *, limit=60000, mask=0):
    words = assemble("\n".join(code), depth=256, pad=False)
    await board.load(words)
    assert await board.command(0x17, 0, mask) == OK
    for i, v in enumerate(limit.to_bytes(4, "little")):
        assert await board.command(0x15, i, v) == OK
    return len(words)


async def finish(board):
    while board.previous & 8:
        await board.cycles()
    values = [await board.command(0x16, r) for r in range(3)]
    return values[0] >> 24 & 7, [v & 255 for v in values]


async def pair_run(w):
    assert await w.target.command(0x14) == OK
    assert await w.controller.command(0x14) == OK
    c = await finish(w.controller)
    t = await finish(w.target)
    assert int(w.tb.oe_a.value) == int(w.tb.oe_b.value) == 0
    return t, c

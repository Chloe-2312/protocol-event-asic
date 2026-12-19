"""One chip on eight wires with pull-ups, and independent models of what is attached."""
import sys
from pathlib import Path
import cocotb
from cocotb.triggers import FallingEdge, Timer

ROOT = Path(__file__).resolve().parents[2]
for folder in ("test", "scripts", "examples/two_roles", "examples/multi_engine"):
    sys.path.insert(0, str(ROOT / folder))
from test_event import Board, OK
from forg_firmware import assemble
from multi_host import setup_frames, select


def words(code):
    return assemble("\n".join(code), depth=256, pad=False)


class Chip(Board):
    """The clock runs on its own, so host frames and attached devices overlap freely."""

    def __init__(self, dut):
        super().__init__(dut)
        self.drivers = {}       # name -> (enable mask, level mask)
        self.bus = 0xff
        self.watchers = []      # called with the wires once per clock
        self.log = None         # (clock, recorder signals) at each change
        self.clock_task = None
        self.oe = self.out = 0

    async def cycles(self, n=1):
        for _ in range(n):
            await FallingEdge(self.dut.clk)
    tick = cycles

    async def clock(self):
        d = self.dut
        d.clk.value = 1
        await Timer(25, unit="ns")
        while True:
            d.clk.value = 0
            await Timer(25, unit="ns")
            if self.log is not None:
                pads = (self.out & self.oe) | (int(d.uio_in.value) & ~self.oe & 255)
                ui = int(d.ui_in.value)
                now = pads | (self.previous & 3) << 8 | (ui >> 1 & 1) << 10 | (ui >> 5 & 1) << 11
                if not self.log or self.log[-1][1] != now:
                    self.log.append((self.cycle, now))
            d.clk.value = 1
            await Timer(25, unit="ns")
            self.cycle += 1
            v = d.uo_out.value
            assert v.is_resolvable, f"Unresolved UO at cycle {self.cycle}: {v}"
            v = int(v)
            for lane in (0, 1):
                if (v ^ self.previous) >> lane & 1:
                    self.edges[lane].append((self.cycle, v >> lane & 1, v >> 3))
            self.previous = v
            oe = int(d.uio_oe.value)
            out = d.uio_out.value
            self.oe = oe
            self.out = int(out) if out.is_resolvable else 0
            assert out.is_resolvable or not oe, "A driven pin is unknown"
            level, driven = 0xff, 0
            for enable, value in [(oe, self.out), *self.drivers.values()]:
                assert not driven & enable & (level ^ value), "Two outputs fight"
                level &= value | ~enable
                driven |= enable
            self.bus = level & 0xff
            for w in self.watchers:
                w(self.bus)
            d.uio_in.value = self.bus

    async def begin(self):
        if self.clock_task:
            self.clock_task.cancel()
        self.dut.uio_in.value = 0xff
        self.dut.ui_in.value = 4
        self.dut.ena.value = 1
        self.dut.rst_n.value = 0
        self.clock_task = cocotb.start_soon(self.clock())
        await self.initialize_after_clock()

    async def initialize_after_clock(self):
        await self.cycles(5)
        self.dut.rst_n.value = 1
        await self.cycles(5)
        self.edges = [[], []]

    async def install(self, engine, code, **options):
        image = words(code)
        await self.send(setup_frames(engine, image, **options))
        return len(image)

    async def start(self, engine):
        await self.send([select(engine)])
        assert await self.command(0x14) == OK

    async def state(self, engine, register=0):
        await self.send([select(engine)])
        v = await self.command(0x16, register)
        return v >> 24 & 7, v & 255


class UartSender:
    """Independent 8N1 source on one wire."""

    def __init__(self, chip, pin, bit=174):
        self.chip, self.pin, self.bit = chip, pin, bit
        chip.drivers[f"uart{pin}"] = (1 << pin, 1 << pin)

    async def level(self, v, clocks):
        self.chip.drivers[f"uart{self.pin}"] = (1 << self.pin, v << self.pin)
        await self.chip.cycles(clocks)

    async def send(self, data, gap=0):
        for byte in data:
            for b in [0, *(byte >> i & 1 for i in range(8)), 1]:
                await self.level(b, self.bit)
            await self.chip.cycles(gap)


class UartMonitor:
    """Decode 8N1 from the wire at mid-bit, with no knowledge of the program."""

    def __init__(self, pin, bit=174):
        self.pin, self.bit, self.t, self.active, self.last = pin, bit, 0, False, 1
        self.data, self.starts, self.n = [], [], 0

    def __call__(self, bus):
        v = bus >> self.pin & 1
        self.n += 1
        if not self.active and self.last and not v:
            self.active, self.t, self.byte = True, 0, 0
            self.starts.append(self.n)
        elif self.active:
            self.t += 1
            k, r = divmod(self.t, self.bit)
            if r == self.bit // 2:
                if k == 0:
                    assert v == 0, "False start"
                elif k <= 8:
                    self.byte |= v << (k - 1)
                else:
                    assert v == 1, "Missing stop bit"
                    self.data.append(self.byte)
                    self.active = False
        self.last = v


class SpiDevice:
    """Independent mode-0 device. It answers each frame with the previous byte inverted."""

    def __init__(self, chip, mosi, sck, miso, cs):
        self.chip, self.pins = chip, (mosi, sck, miso, cs)
        self.received, self.reply, self.sck, self.selected = [], 0xff, 0, False

    def __call__(self, bus):
        mosi, sck, miso, cs = self.pins
        clk, sel = bus >> sck & 1, not bus >> cs & 1
        if sel and not self.selected:
            assert not clk
            self.bits, self.byte = 0, 0
        elif not sel and self.selected:
            assert self.bits == 8, "Short frame"
            self.received.append(self.byte)
            self.reply = self.byte ^ 0xff
        elif sel and clk and not self.sck:
            self.byte = self.byte << 1 | bus >> mosi & 1
            self.bits += 1
        self.selected, self.sck = sel, clk
        if sel:
            shown = self.bits if not clk else self.bits - 1
            self.chip.drivers["spi"] = (1 << miso, (self.reply >> max(0, 7 - shown) & 1) << miso)
        else:
            self.chip.drivers.pop("spi", None)


class I2cPort:
    """Adapter for the independent controller model used by the two-role tests."""

    def __init__(self, chip):
        self.chip = chip

    @property
    def external(self):
        return None

    @external.setter
    def external(self, v):
        self.chip.drivers["i2c"] = v

    @property
    def bus(self):
        return self.chip.bus

    async def tick(self, n=1):
        await self.chip.cycles(n)

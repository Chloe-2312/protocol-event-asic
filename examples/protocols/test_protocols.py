"""Pin-level protocol peers. No internal nets, instruction pointers or force statements."""
import json
from pathlib import Path

import cocotb
from test_event import Board, OK
from forg_firmware import assemble
import programs

DONE, FAULT, TIMEOUT = 2, 3, 4


def save(name, rows):
    Path(f"{name}-trace.json").write_text(json.dumps(rows, indent=2) + "\n")


class Bench(Board):
    model = None

    async def cycles(self, n=1):
        if self.model is None:
            return await super().cycles(n)
        for _ in range(n):
            await super().cycles()
            oe = int(self.dut.uio_oe.value)
            out = int(self.dut.uio_out.value) if oe else 0
            if self.previous & 8:
                assert self.duration is None
                if self.begin is None:
                    self.begin = self.cycle
                self.dut.uio_in.value = self.model.tick(self.cycle - self.begin, oe, out)
            else:
                assert oe == 0
                if self.begin is not None and self.duration is None:
                    self.duration = self.cycle - self.begin

    async def configure(self, budget, mask=0):
        self.budget = budget
        assert await self.command(0x17, 0, mask) == OK
        for i, b in enumerate(budget.to_bytes(4, 'little')):
            assert await self.command(0x15, i, b) == OK

    async def upload(self, code):
        words = assemble("\n".join(code), depth=256, pad=False)
        self.length = len(words)
        await self.load(words)

    async def exchange(self, model, status, regs=()):
        self.model, self.begin, self.duration = model, None, None
        self.dut.uio_in.value = 0xff
        await self.cycles(5)
        assert await self.command(0x14) == OK
        assert self.begin is not None
        while self.duration is None and self.cycle <= self.begin + self.budget:
            await self.cycles(10)
        self.model = None
        assert self.duration is not None and self.duration <= self.budget
        if status == TIMEOUT:
            assert self.duration == self.budget
        assert int(self.dut.uio_oe.value) == 0 and not any(self.edges)
        values = [await self.command(0x16, r) for r in (regs or [0])]
        assert all((v >> 24) & 7 == status for v in values), (values, status)
        record = dict(words=self.length, cycles=self.duration, status=status)
        if regs:
            record["rx"] = [v & 255 for v in values]
        return record


class UartSource:
    def __init__(self, baud, byte, *, skew=0, glitch=False, bad_stop=False, phase=0):
        self.byte = byte
        self.rate = baud * (100 + skew)
        self.delay = 21 + phase + (round(20_000_000 / baud) if glitch else 0)
        self.glitch = glitch
        self.bad_stop = bad_stop

    def tick(self, t, oe, out):
        assert oe == 0
        if self.byte is None or t < self.delay:
            bit = int(not (self.glitch and 12 <= t < 24))
        else:
            i = (t - self.delay) * self.rate // 2_000_000_000
            bit = (0 if i == 0 else (self.byte >> (i-1)) & 1 if i <= 8
                   else int(not self.bad_stop or i > 9))
        return 0xfe | bit


@cocotb.test()
async def receive_uart_frames(dut):
    bench = Bench(dut)
    await bench.initialize()
    rows = []
    for baud in (115200, 57600, 9600):
        await bench.configure(24000 if baud == 9600 else 5000)
        await bench.upload(programs.uart_rx(baud))
        cases = [(0x96, 0)]
        if baud == 115200:
            cases = [(0, -2), (0xff, 2), (0x96, 0), (0x55, -2), (0xaa, 2),
                     (0x42, 0), (None, 0), (0x81, 0)]
        for i, (byte, skew) in enumerate(cases):
            bad_stop = byte == 0x42
            status = TIMEOUT if byte is None else FAULT if bad_stop else DONE
            source = UartSource(baud, byte, skew=skew, phase=i % 3,
                                glitch=byte == 0x96, bad_stop=bad_stop)
            row = await bench.exchange(source, status, [1] if status == DONE else [])
            if status == DONE:
                assert row['rx'] == [byte]
            rows.append(dict(baud=baud, sent=byte, skew_percent=skew,
                             false_start=source.glitch, bad_stop=bad_stop, **row))
    save("uart", rows)


class SpiTarget:
    """Sample on leading edges for modes 0/2, trailing for 1/3."""
    def __init__(self, mode, reply):
        self.idle = int(mode in (2, 3))
        self.sample_level = int(mode in (0, 3))
        self.reply = reply
        self.selected = self.complete = False
        self.bits, self.edges = [], []
        self.sck, self.miso = self.idle, 0
        self.mosi = None

    def tick(self, t, oe, out):
        if not oe:
            assert not self.selected
            return 0xff
        assert oe == 11
        sck, cs, mosi = (out >> 1) & 1, out & 8, out & 1
        if cs:
            assert sck == self.idle
            if self.selected:
                assert len(self.edges) == 16 and len(self.bits) == 8
                self.complete, self.selected = True, False
        elif not self.selected:
            assert not self.complete and sck == self.idle
            self.selected = True
            self.miso = self.reply >> 7 if self.sample_level != self.idle else 0
        elif sck != self.sck:
            self.edges.append(t)
            if sck == self.sample_level:
                assert self.mosi == mosi, "MOSI changed on the sample edge"
                self.bits.append(mosi)
            elif len(self.bits) < 8:
                self.miso = (self.reply >> (7-len(self.bits))) & 1
        self.sck, self.mosi = sck, mosi
        return 0xfb | (self.miso << 2)


@cocotb.test()
async def exchange_all_spi_modes(dut):
    bench = Bench(dut)
    await bench.initialize()
    await bench.configure(1000)
    rows = []
    for mode, tx in enumerate([0xa6, 0x5b, 0x81, 0x7e]):
        await bench.upload(programs.spi(mode, tx))
        for reply in (0x96, 0x69, 0, 0xff):
            target = SpiTarget(mode, reply)
            row = await bench.exchange(target, DONE, [1])
            assert target.complete and target.bits == [(tx >> k) & 1 for k in reversed(range(8))]
            assert row["rx"] == [reply]
            assert all(b-a == 20 for a, b in zip(target.edges, target.edges[1:])), target.edges
            rows.append(dict(mode=mode, tx=tx, reply=reply, edges=target.edges, **row))
    save("spi", rows)


class RegisterTarget:
    """Resolve an open-drain bus. Validate each START, byte, ACK and STOP on pins."""
    def __init__(self, address, reg, *, write=None, reply=None, nack=None, stretch=0):
        self.events = ["start"]
        self.index = 0
        self.scl = self.sda = 1
        self.stretch = stretch
        self.left = 0
        self.low, self.high = [], []
        self.rise = self.fall = None
        self.last_data = self.start_edge = None
        self.setup = []
        self.hold = []
        self.restart_setup = None
        self.target_sda = 1
        self.controller_bytes = []
        self.current = 0
        self.nbits = 0
        self.ack_bits = []
        self.started = False

        def byte(value, owner):
            self.events.extend((owner, (value >> i) & 1) for i in reversed(range(8)))

        def send(value, phase):
            byte(value, "controller")
            self.events.append(("target_ack", int(nack == phase)))
            return nack != phase

        if send(address << 1, "address") and send(reg, "register"):
            if write is not None:
                for i, b in enumerate(write):
                    if not send(b, f"data{i}"):
                        break
            else:
                self.events.append("restart")
                if send(address << 1 | 1, "read_address"):
                    for i, b in enumerate(reply):
                        byte(b, "target")
                        self.events.append(("controller_ack", int(i == len(reply)-1)))
        self.events.append("stop")

    def tick(self, t, oe, out):
        assert not (oe & ~0x81) and (out & 0x81) == 0
        host_sda = int(not (oe & 1))
        scl = int(not (oe & 128))
        event = self.events[self.index] if self.index < len(self.events) else None
        if scl and self.left:
            scl = 0
            if self.left > 0:
                self.left -= 1
        if self.scl and not scl:
            if self.start_edge is not None:
                self.hold.append(t - self.start_edge)
                self.start_edge = None
            if self.rise is not None:
                self.high.append(t - self.rise)
            self.fall = t
            self.target_sda = event[1] if isinstance(event, tuple) and event[0].startswith("target") else 1
            if self.index == 5:
                self.left = self.stretch
        sda = host_sda & self.target_sda
        if not scl and sda != self.sda:
            self.last_data = t
        if scl and self.scl and self.sda != sda:
            assert event in ("start", "restart", "stop"), (t, self.index, event)
            assert sda == int(event == "stop")
            if event != "stop":
                self.start_edge = t
            if event == "restart":
                self.restart_setup = t-self.rise
            if event != 'start':
                assert self.rise is not None
                self.high.append(t-self.rise)
                self.rise = None
            self.started = event != "stop"
            self.index += 1
        if scl and not self.scl:
            if self.last_data is not None:
                self.setup.append(t-self.last_data)
            self.low.append(t-self.fall)
            self.rise = t
            assert self.started and self.sda == sda
            if event in ("restart", "stop"):
                assert sda == int(event == "restart")
            else:
                owner, value = event
                if owner.startswith("target"):
                    assert host_sda, "Controller drove SDA during target data or ACK"
                assert sda == value, (t, self.index, owner, value, sda)
                if owner == "controller":
                    self.current = (self.current << 1) | sda
                    self.nbits += 1
                    if self.nbits == 8:
                        self.controller_bytes.append(self.current)
                        self.nbits = self.current = 0
                if owner == "controller_ack":
                    self.ack_bits.append(sda)
                self.index += 1
        self.scl, self.sda = scl, sda
        return 0x7e | (scl << 7) | sda


@cocotb.test()
async def read_write_i2c_registers(dut):
    bench = Bench(dut)
    await bench.initialize()
    await bench.configure(11000, 0x81)
    rows = []
    for khz, address, reg in [(100, 0x50, 0x12), (400, 0x2d, 0xa3)]:
        for op, size in (("write", 2), ("read", 2), ("write", 1), ("read", 1)):
            write = [0x96, 0x69][:size] if op == "write" else None
            await bench.upload(programs.i2c(address, reg, data=write, count=size, khz=khz))
            cases = [(None, 0), (None, 37)]
            if size == 1:
                cases = [(None, 0)]
            elif khz == 400:
                cases += ([("address", 0), ("register", 0), ("data0", 0), ("data1", 0)]
                          if write else [("read_address", 0), (None, -1), (None, 0)])
            for i, (nack, stretch) in enumerate(cases):
                reply = None if write else ([0x80, 0x01] if i == 0 else [0, 0xff])[:size]
                target = RegisterTarget(address, reg, write=write, reply=reply, nack=nack, stretch=stretch)
                status = TIMEOUT if stretch < 0 else FAULT if nack else DONE
                row = await bench.exchange(target, status, [0, 2][:size] if reply and status == DONE else [])
                if status == TIMEOUT:
                    assert target.index == 5 and target.scl == 0
                else:
                    assert target.index == len(target.events) and not target.started
                    assert target.scl == target.sda == 1
                    lo, hi = (100, 100) if khz == 100 else (30, 20)
                    assert min(target.setup) >= (5 if khz == 100 else 2)
                    assert min(target.hold) >= (80 if khz == 100 else 12)
                    if target.restart_setup is not None:
                        assert target.restart_setup >= (94 if khz == 100 else 12)
                    # SCL is polled every four clocks. A 37-clock extension
                    # is noticed after 40 clocks, leaving three extra high.
                    for widths, nominal, extra in ((target.low, lo, stretch),
                                                   (target.high, hi, (-stretch) % 4)):
                        expected = [nominal] * len(widths)
                        if stretch:
                            expected[4] += extra
                        assert widths == expected, (widths, expected)
                    if status == DONE and reply:
                        assert row["rx"] == reply and target.ack_bits == [0]*(size-1) + [1]
                rows.append(dict(khz=khz, operation=op, size=size, target_nack=nack,
                                 stretch_clocks=stretch, transmitted=target.controller_bytes,
                                 read_ack_bits=target.ack_bits, restart_setup=target.restart_setup,
                                 low=target.low, high=target.high, **row))
    save("i2c", rows)

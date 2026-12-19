"""The SFT instruction as SPI controller and SPI target, all four modes."""
import json
import random
from pathlib import Path
import cocotb
from cocotb.triggers import Timer
from multi_bench import Chip, words
from multi_host import data_write, pin_map, select
from stream_programs import spi_memory, spi_shift_controller
from test_multi import DONE, RUN, TIMEOUT, peek

results = {}


def save(name, value):
    results[name] = value
    Path("shift-trace.json").write_text(json.dumps(results, indent=1) + "\n")


class Peer:
    """Independent target in any mode. Replies come from a list, data change half a period early."""

    def __init__(self, chip, mode, replies):
        self.chip, self.replies = chip, replies
        self.idle, self.phase = divmod(mode, 2)
        self.sck, self.cs = self.idle, 1
        self.got, self.edges, self.n = [], [], 0

    def show(self):
        k = len(self.got)
        bit = self.replies[k // 8 % len(self.replies)] >> (7 - k % 8) & 1
        self.chip.drivers["peer"] = (4, bit << 2)

    def __call__(self, bus):
        self.n += 1
        mosi, sck, cs = bus & 1, bus >> 1 & 1, bus >> 3 & 1
        if cs:
            self.chip.drivers.pop("peer", None)
        elif self.cs:
            assert sck == self.idle
            self.show()
        elif sck != self.sck:
            self.edges.append(self.n)
            if (sck != self.idle) != self.phase:
                self.got.append(mosi)
            else:
                self.show()
        self.sck, self.cs = sck, cs

    def bytes(self):
        assert len(self.got) % 8 == 0
        return [int("".join(map(str, self.got[i:i + 8])), 2) for i in range(0, len(self.got), 8)]


@cocotb.test()
async def controller_all_modes(dut):
    rng, rows = random.Random(3), []
    for mode in range(4):
        b = Chip(dut)
        await b.begin()
        for half in (3, 4, 10, 258):
            n = 4 if half == 258 else 24
            send, reply = ([rng.randrange(256) for _ in range(n)] for _ in range(2))
            size = await b.install(0, spi_shift_controller(mode, n, half), owned=0x0b, limit=10**6)
            await b.send([data_write(a, v) for a, v in enumerate(send)])
            peer = Peer(b, mode, reply)
            b.watchers = [peer]
            await b.start(0)
            while b.previous >> 3 & 1:
                await b.cycles(50)
            assert (await b.state(0))[0] == DONE
            assert peer.bytes() == send, (mode, half)
            assert [await peek(b, a, 1) for a in range(n)] == reply, (mode, half)
            gaps = {y - x for i, (x, y) in enumerate(zip(peer.edges, peer.edges[1:])) if i % 16 != 15}
            assert gaps == {half}
            rows.append(dict(mode=mode, half_period_clocks=half, bytes=n, words=size))
        b.clock_task.cancel()
    dut._log.info("case controller: 4 modes, half periods 3, 4, 10, 258 clocks")
    save("controller", rows)


class Master:
    """Independent controller with its own time base, not aligned to the chip clock."""

    def __init__(self, chip, mode, half_ps):
        self.b, self.half = chip, half_ps
        self.idle, self.phase = divmod(mode, 2)
        self.drive(1, self.idle, 0)

    def drive(self, cs, sck, mosi):
        b = self.b
        b.drivers["master"] = (11, cs << 3 | sck << 1 | mosi)
        self.now = cs << 3 | sck << 1 | mosi
        b.dut.uio_in.value = self.now | (0xf4 & b.bus)

    def miso(self):
        oe, out = self.b.dut.uio_oe.value, self.b.dut.uio_out.value
        return int(out) >> 2 & 1 if int(oe) & 4 else 1     # The pull-up.

    async def frame(self, data, bits=None):
        stream = [v >> i & 1 for v in data for i in range(7, -1, -1)][:bits]
        got = 0
        self.drive(0, self.idle, stream[0])
        await Timer(max(self.half, 1_000_000), unit="ps")
        for i, bit in enumerate(stream):
            if self.phase:
                self.drive(0, 1 - self.idle, bit)
                await Timer(self.half, unit="ps")
                got = got << 1 | self.miso()
                self.drive(0, self.idle, bit)
            else:
                got = got << 1 | self.miso()
                self.drive(0, 1 - self.idle, bit)
                await Timer(self.half, unit="ps")
                self.drive(0, self.idle, (stream + [bit])[i + 1])
            await Timer(self.half, unit="ps")
        self.drive(1, self.idle, 0)
        await Timer(1_000_000, unit="ps")
        return list(got.to_bytes((len(stream) + 7) // 8, "big"))


@cocotb.test()
async def target_memory_speed(dut):
    rows = []
    for mode in range(4):
        b = Chip(dut)
        await b.begin()
        rng = random.Random(mode)
        content = [rng.randrange(256) for _ in range(256)]
        size = await b.install(0, spi_memory(mode), owned=0x04, limit=2**31)
        await b.send([data_write(a, v) for a, v in enumerate(content)])
        Master(b, mode, 1)
        await b.cycles(5)
        await b.start(0)
        for khz in (1000, 2000, 2500, 3300):
            good, trials = 0, 10
            for k in range(trials):
                m = Master(b, mode, round(1e9 / khz / 2))
                await Timer(5003 * k + 1, unit="ps")        # 10 phases of the 50 ns clock.
                a, data = rng.randrange(256), [rng.randrange(256) for _ in range(6)]
                await m.frame([2, a, *data])
                want = list(content)
                for i, v in enumerate(data):
                    want[(a + i) % 256] = v
                start = (a - 2) % 256
                got = (await m.frame([3, start] + [0] * 10))[2:]
                ok = got == (want * 2)[start:start + 10]
                good += ok
                if ok:
                    content = want
                else:   # Too fast for this mode. Restore the memory and stop.
                    await b.send([data_write(i, v) for i, v in enumerate(content)])
                    break
            rows.append(dict(mode=mode, khz=khz, passed=good == trials))
            if khz <= 1000:
                assert good == trials, (rows[-1], k, good, got)
        # Aborted frames must not write, and the next frame must work.
        for khz in (1000,):
            m = Master(b, mode, 500_000)
            for bits in (3, 8, 13, 16, 21, 23):
                await m.frame([2, 0x40, 0xee], bits)
            assert (await m.frame([0x9f, 0x40, 0xee]))[1:] == [0xff, 0xff], "MISO is released"
            assert (await m.frame([3, 0x40, 0]))[2:] == [content[0x40]]
            await m.frame([2, 0x40, 0x77, 0xee], 27)
            content[0x40] = 0x77
            assert (await m.frame([3, 0x40, 0, 0]))[2:] == content[0x40:0x42]
        assert (await b.state(0))[0] == RUN
        dut._log.info("case target mode %d (%d words): %s", mode, size,
                      {r["khz"]: r["passed"] for r in rows[-4:]})
        b.clock_task.cancel()
    save("target", rows)


@cocotb.test()
async def one_chip_plays_both_ends(dut):
    """Engine 0 is the controller and engine 1 the device, on the same four wires."""
    rows = []
    for mode in range(4):
        b = Chip(dut)
        await b.begin()
        content = [(37 * a + 11) & 255 for a in range(64)]
        for half in (10, 5, 4):
            await b.install(0, spi_shift_controller(mode, 18, half), owned=0x0b, limit=10**5)
            await b.send([data_write(a, v) for a, v in enumerate([3, 8] + [0] * 16)])
            await b.send([select(1)])
            if half == 10:
                await b.install(1, spi_memory(mode), owned=0x04, limit=2**31)
                await b.send([data_write(a, v) for a, v in enumerate(content)])
                await b.start(1)
            await b.start(0)
            while b.previous >> 3 & 1:
                await b.cycles(50)
            await b.send([select(0)])
            got = [await peek(b, a, 1) for a in range(2, 18)]
            rows.append(dict(mode=mode, half_period_clocks=half, correct=got == content[8:24]))
            if half == 10:
                assert got == content[8:24], (mode, half)
        b.clock_task.cancel()
    dut._log.info("case both ends: %s", [(r["mode"], r["half_period_clocks"], r["correct"]) for r in rows])
    save("both_ends", rows)

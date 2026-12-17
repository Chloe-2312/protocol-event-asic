"""A chip plays an SPI target for another chip and for a controller model."""
import json
from pathlib import Path
import cocotb
from test_event import OK
from programs import spi
import bus_targets as targets
from target_bench import DONE, FAULT, TIMEOUT, prepare, setup, finish, pair_run


async def spi_external(w, mode, value, half, bits=8):
    """Independent controller. Reads MISO one half period after it must change."""
    idle, phase = divmod(mode, 2)
    got = 0

    async def put(cs, sck, mosi, n):
        w.external = (11, cs << 3 | sck << 1 | mosi)
        await w.tick(n)
    await put(1, idle, 0, 20)
    await put(0, idle, 0 if phase else value >> 7, half)
    for i in range(bits):
        b = value >> (7 - i) & 1
        if phase:
            await put(0, 1 - idle, b, half)
            got = got << 1 | w.bus >> 2 & 1
            await put(0, idle, b, half)
        else:
            got = got << 1 | w.bus >> 2 & 1
            await put(0, 1 - idle, b, half)
            await put(0, idle, value >> (6 - i) & 1 if i < 7 else b, half)
    await put(1, idle, 0, 20)
    return got


@cocotb.test()
async def spi_target(dut):
    w = await prepare(dut)
    rows = []
    for mode, sent, reply in ((0, 0xa6, 0x69), (1, 0x81, 0x7e), (2, 0x3c, 0xc5), (3, 0x5b, 0x9a)):
        words = await setup(w.target, targets.spi_target(mode, reply), limit=20000)
        await setup(w.controller, spi(mode, sent), limit=2000)
        (ts, t), (cs, c) = await pair_run(w)
        assert (ts, t[1], cs, c[1]) == (DONE, sent, DONE, reply), (mode, ts, t, cs, c)
        rows.append(dict(case="two chips", mode=mode, target_words=words, controller_sent=sent,
                         target_read=t[1], target_sent=reply, controller_read=c[1]))
        w.external = (11, 8 | (mode >> 1) << 1)
        for half in (40, 20, 16):
            good = 0
            values = (0xa6, 0x59, 0x00, 0xff, 0x81)
            for k, value in enumerate(values):
                assert await w.target.command(0x14) == OK
                await w.tick(k)  # Shift the controller against the polling loops.
                got = await spi_external(w, mode, value, half)
                status, regs = await finish(w.target)
                good += (got, status, regs[1]) == (reply, DONE, value)
            rows.append(dict(case="controller model", mode=mode, half_period_clocks=half, correct=good, of=len(values)))
            assert good == len(values) or half < 20
        assert await w.target.command(0x14) == OK
        await spi_external(w, mode, 0xa6, 40, bits=3)
        status, _ = await finish(w.target)
        assert status == FAULT
        rows.append(dict(case="deselected after three bits", mode=mode, status=status))
        w.external = None
        dut._log.info("case SPI %s", rows[-5:])
    await setup(w.target, targets.spi_target(3, None), limit=5000)
    (ts, _), (cs, c) = await pair_run(w)
    assert (ts, cs, c[1]) == (TIMEOUT, DONE, 0xff)
    rows.append(dict(case="no reply", controller_read=c[1]))
    Path("spi_target-trace.json").write_text(json.dumps(rows, indent=1) + "\n")

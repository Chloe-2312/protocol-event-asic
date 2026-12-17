"""Two bytes per selection at up to 1 MHz, against a controller model."""
import json
from pathlib import Path
import cocotb
from test_event import OK
import bus_targets as targets
from target_bench import DONE, prepare, setup, finish

REPLY = {0: (0x69, 0xc5), 1: (0x7e, 0x81), 2: (0x00, 0xff), 3: (0x9a, 0x36)}


async def exchange(w, mode, data, half):
    """Read MISO one half period after the edge that must change it."""
    idle, phase = divmod(mode, 2)
    bits = [byte >> i & 1 for byte in data for i in range(7, -1, -1)]
    got = 0

    async def put(cs, sck, mosi, n):
        w.external = (11, cs << 3 | sck << 1 | mosi)
        await w.tick(n)
    await put(1, idle, 0, 20)
    await put(0, idle, 0 if phase else bits[0], 20)
    for i, b in enumerate(bits):
        if phase:
            await put(0, 1 - idle, b, half)
            got = got << 1 | w.bus >> 2 & 1
            await put(0, idle, b, half)
        else:
            got = got << 1 | w.bus >> 2 & 1
            await put(0, 1 - idle, b, half)
            await put(0, idle, (bits + [b])[i + 1], half)
    await put(1, idle, 0, 20)
    return divmod(got, 256)


@cocotb.test()
async def spi_fast(dut):
    w = await prepare(dut)
    rows = []
    for mode, reply in REPLY.items():
        words = await setup(w.target, targets.spi_target_fast(mode, reply), limit=5000)
        for half in (20, 10, 9):
            good = 0
            for k in range(12):
                data = (0xa6, 0x59, 0x00, 0xff, 0x81, 0x3c)[k % 6], (0x5a, 0x01, 0xfe)[k % 3]
                w.external = (11, 8 | (mode >> 1) << 1)
                assert await w.target.command(0x14) == OK
                await w.tick(k)  # Shift the controller against the polling loops.
                got = await exchange(w, mode, data, half)
                status, regs = await finish(w.target)
                good += (got, status, regs[1], regs[0]) == (reply, DONE, *data)
            assert good == 12 or half < 10, (mode, half, good)
            rows.append(dict(mode=mode, target_words=words, half_period_clocks=half, correct=good, of=12))
        w.external = None
        dut._log.info("case %s", rows[-3:])
    Path("spi_fast-trace.json").write_text(json.dumps(rows, indent=1) + "\n")

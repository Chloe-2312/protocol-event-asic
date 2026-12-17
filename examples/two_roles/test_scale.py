"""Role two, another device. An independent HX711 controller reads the chip."""
import json
from pathlib import Path
import cocotb
from test_event import Board, OK
from forg_firmware import assemble
import role_programs as rp


@cocotb.test()
async def rehearse_scale_faults(dut):
    b = Board(dut)
    await b.initialize()
    dut.uio_in.value = 0xef
    for i, v in enumerate((60000).to_bytes(4, "little")):
        assert await b.command(0x15, i, v) == OK
    rows = []

    async def run(n, sck):
        dut.uio_in.value = 0xef | sck << 4
        await b.cycles(n)
        return int(dut.uio_out.value) & 1 if int(dut.uio_oe.value) & 1 else 1

    for name, sample, late, patience in [("normal", 0x012345, 0, 4000), ("out of range", 0x7fffff, 0, 4000),
            ("negative limit", 0x800000, 0, 4000), ("late", 0x012345, 40, 20000), ("silent", None, 0, 20000)]:
        image = assemble("\n".join(rp.scale_source(sample, late=late)), depth=256, pad=False)
        await b.load(image)
        assert await b.command(0x14) == OK
        waited = 0
        while await run(1, 0) and waited < patience:
            waited += 1
        value = None
        if waited < patience:
            value = 0
            for pulse in range(25):
                high = await run(40, 1)  # 2 us high, sample before the falling edge.
                if pulse < 24:
                    value = value << 1 | high
                else:
                    assert high == 1
                await run(40, 0)
        assert value == sample
        if sample is None:
            while b.previous & 8:
                await b.cycles()
        await b.cycles(60)
        status = await b.command(0x16) >> 24 & 7
        assert status == (4 if sample is None else 2) and int(dut.uio_oe.value) == 0
        rows.append(dict(case=name, device_words=len(image), read=value, waited=waited))
        dut._log.info("%s", rows[-1])
    Path("scale-trace.json").write_text(json.dumps(rows, indent=1))

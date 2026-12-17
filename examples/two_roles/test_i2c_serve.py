"""One I2C target program serves a chip and a controller model without a restart."""
import json
from pathlib import Path
import cocotb
from test_event import OK
from programs import i2c
import bus_targets as targets
from target_bench import DONE, TIMEOUT, prepare, setup, finish
from i2c_bus import Monitor, I2cController


@cocotb.test()
async def i2c_serve(dut):
    w = await prepare(dut)
    rows = []
    address, register, reply = 0x50, 0x12, (0x96, 0x69)
    for khz, lo, hi in ((100, 100, 100), (400, 30, 20)):
        words = await setup(w.target, targets.i2c_target(address, register, reply, serve=True, stretch=khz == 400),
                            mask=0x81, limit=300000)
        await setup(w.controller, i2c(address, register, khz=khz, count=2), mask=0x81, limit=30000)
        model = I2cController(w, lo, hi)
        assert await w.target.command(0x14) == OK
        begin = w.target.cycle

        async def live():
            """The host reads both registers while the program keeps running."""
            values = [await w.target.command(0x16, r) for r in (1, 0)]
            assert all(v >> 24 & 7 == 1 for v in values)
            return [v & 255 for v in values]

        read = "S A0A 12A S A1A 96A 69N P"
        for k, (who, args, want) in enumerate([
                ("chip", {}, read), ("model", dict(data=[0x3c]), "S A0A 12A 3CA P"), ("chip", {}, read),
                ("model", dict(data=[0x81, 0x7e]), "S A0A 12A 81A 7EA P"), ("model", dict(count=1), "S A0A 12A S A1A 96N P"),
                ("model", dict(address=0x2d, count=1), "S 5AN P"), ("model", dict(register=0x13, count=1), "S A0A 13N P"),
                ("chip", {}, read)]):
            w.monitor = Monitor()
            await w.tick(200 + 7 * k)
            if who == "chip":
                assert await w.controller.command(0x14) == OK
                status, c = await finish(w.controller)
                assert (status, c[0], c[2]) == (DONE, *reply)
            else:
                w.external = (0, 0)
                a = dict(address=address, register=register) | args
                await model.transfer(a.pop("address"), a.pop("register"), **a)
                w.external = None
            text = " ".join(w.monitor.text)
            w.monitor = None
            assert text == want, (khz, k, text)
            seen = await live()
            if "data" in args:
                assert seen[:len(args["data"])] == args["data"]
                kept = seen[0]
            elif k:
                assert seen[0] == kept, "Reads and refused transfers keep the written byte"
            rows.append(dict(controller_khz=khz, by=who, bus=text, target_words=words, live_R1=seen[0]))
        used = w.target.cycle - begin
        assert (await finish(w.target))[0] == TIMEOUT and int(dut.oe_a.value) == 0
        dut._log.info("case %d kHz: eight transfers on one start, %d clocks, %d words", khz, used, words)
    Path("i2c_serve-trace.json").write_text(json.dumps(rows, indent=1) + "\n")

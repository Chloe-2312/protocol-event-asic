"""A chip plays an I2C register for another chip and for a controller model."""
import json
from pathlib import Path
import cocotb
from test_event import OK
from programs import i2c
import bus_targets as targets
from target_bench import DONE, FAULT, TIMEOUT, prepare, setup, finish, pair_run
from i2c_bus import Monitor, I2cController

GROUPS = {"100": (100, False), "400": (400, True)}


@cocotb.test()
async def i2c_target(dut):
    w = await prepare(dut)
    rows = []
    address, register, reply = 0x50, 0x12, (0x96, 0x69)

    async def chips(name, want, khz, data=None):
        w.monitor = Monitor()
        (ts, t), (cs, c) = await pair_run(w)
        text = " ".join(w.monitor.text)
        rises = w.monitor.rises
        period = min((b - a for a, b in zip(rises[1:8], rises[2:9])), default=None)
        w.monitor = None
        assert (ts, cs) == want[:2] and text == want[2], (name, ts, t, cs, c, text)
        rows.append(dict(case=name, controller_khz=khz, bus=text, target_status=ts, controller_status=cs,
                         shortest_period_clocks=period))
        dut._log.info("case %s", rows[-1])
        return t, c

    for khz, stretch in GROUPS.values():
        lo, hi = {100: (100, 100), 400: (30, 20)}[khz]
        words = await setup(w.target, targets.i2c_target(address, register, reply, stretch=stretch), mask=0x81, limit=40000)
        await setup(w.controller, i2c(address, register, khz=khz, data=[0x3c, 0x81]), mask=0x81, limit=30000)
        t, _ = await chips("two chips, write", (DONE, DONE, "S A0A 12A 3CA 81A P"), khz)
        assert (t[1], t[0]) == (0x3c, 0x81)
        await setup(w.controller, i2c(address, register, khz=khz, count=2), mask=0x81, limit=30000)
        _, c = await chips("two chips, read", (DONE, DONE, "S A0A 12A S A1A 96A 69N P"), khz)
        assert (c[0], c[2]) == reply
        host = I2cController(w, lo, hi)
        for k, (name, args, acks, got, status) in enumerate([
                ("write", dict(data=[0x00]), 3, [], DONE), ("write", dict(data=[0xff]), 3, [], DONE),
                ("write", dict(data=[0x80, 0x01]), 4, [], DONE),
                ("read", dict(count=1), 3, [0x96], DONE), ("read", dict(count=2), 3, [0x96, 0x69], DONE),
                ("unknown register", dict(register=0x13, count=1), 1, [], FAULT),
                ("another address, then ours", dict(count=2), 3, [0x96, 0x69], DONE)]):
            w.external = (0, 0)
            w.monitor = Monitor()
            assert await w.target.command(0x14) == OK
            await w.tick(50 + 3 * k)
            if "then" in name:
                a, _ = await host.transfer(0x2d, register, count=1)
                assert a == [False] and w.target.previous & 8
                await w.tick(lo)
            a, g = await host.transfer(address, args.pop("register", register), **args)
            s, regs = await finish(w.target)
            assert (sum(a), g, s) == (acks, got, status), (name, a, g, s)
            if "data" in args:
                assert [regs[1], regs[0]][:len(args["data"])] == args["data"]
            rows.append(dict(case="controller model, " + name, controller_khz=khz, bus=" ".join(w.monitor.text),
                             target_status=s, target_words=words))
            w.monitor = w.external = None
        dut._log.info("case model %d kHz: %s", khz, [r["bus"] for r in rows[-7:]])
        if khz == 100:  # The 100 kHz read program is still in the controller.
            await setup(w.target, targets.i2c_target(address, register, reply, hang=True), mask=0x81, limit=40000)
            # Held during the ninth bit, so the address byte is never acknowledged.
            await chips("two chips, clock held low", (TIMEOUT, TIMEOUT, "S"), khz)
    Path("i2c_target-trace.json").write_text(json.dumps(rows, indent=1) + "\n")

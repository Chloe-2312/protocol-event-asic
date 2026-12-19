"""Trigger latency while four engines, the recorder and the host are all busy.

Same measurement as examples/latency: the trigger edge is applied at 25 points
of the clock period and the output edge is timed on the pin.
"""
import json
import os
from pathlib import Path
import cocotb
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time
from multi_bench import Chip, OK, words
from event_host import program_packets, task_packets
from forg_loader import packet
from multi_host import data_write, pin_map, record_frames, select, setup_frames
from stream_programs import i2c_memory
from test_multi import gateway

PERIOD = 50_000
PHASES = range(1, 50, 2)


async def watch(dut, rises):
    last = 0
    while True:
        await dut.uo_out.value_change
        v = dut.uo_out.value
        now = int(v) & 1 if v.is_resolvable else last
        if now and not last:
            rises.append(int(get_sim_time("ps")))
        last = now


async def fire(b, pin, delay, out):
    await Timer(delay, unit="ps")
    out.append(int(get_sim_time("ps")))
    b.inputs |= 1 << pin
    b.dut.ui_in.value = b.inputs
    await Timer(10 * PERIOD, unit="ps")
    b.inputs &= ~(1 << pin)
    b.dut.ui_in.value = b.inputs


async def traffic(i2c):
    n = 0
    while True:
        await i2c.transfer(0x50, n % 16, count=2)
        n += 1


async def feed(source):
    n = 0
    while True:
        await source.send([n * 37 & 255])
        n += 1


async def host_activity(b, host, until):
    n = 0
    if host == "silent":
        await b.cycles(until - b.cycle)
    upload = program_packets(words(["WAIT 3"] * 200 + ["HALT"]))
    if host == "loading a program":
        await b.frame(select(3))
    while b.cycle < until:
        if host == "writing data memory":
            await b.frame(data_write(64 + n % 64, n & 255))
        elif host == "loading a program":
            await b.frame(upload[n % len(upload)])
        elif host == "reading status":
            await b.frame(packet(0x1e))
        n += 1


CASES = [("encoder", "four protocols", "silent"), ("encoder", "four protocols", "writing data memory"),
         ("encoder", "four protocols", "reading status"), ("encoder", "three protocols", "loading a program"),
         ("encoder", "all waiting on each other", "writing data memory"), ("ready", "four protocols", "writing data memory"),
         ("encoder", "shifting at 3.3 MHz", "writing data memory")]
# Gate simulation is slow: LATENCY_CASES=1 runs only the second case.
if "LATENCY_CASES" in os.environ:
    CASES = [CASES[int(i)] for i in os.environ["LATENCY_CASES"].split(",")]


@cocotb.test()
async def trigger_latency_with_everything_running(dut):
    rows, rises = [], []
    for trigger, engines, host in CASES:
        b = Chip(dut)
        await b.begin()
        watcher = cocotb.start_soon(watch(dut, rises))
        tasks = []
        if engines == "all waiting on each other":
            await b.send([pin_map(0)])
            for e in range(4):
                await b.install(e, [f"GET R0, {(e + 1) % 4}", "HALT"], owned=3 << 2 * e, limit=2**31)
                await b.start(e)
        elif engines == "shifting at 3.3 MHz":
            await b.send([pin_map(0)])
            shift = ["DIR 3", "a:", "SFT R0, R1, 4", "JMP a"]
            for e in range(4):
                await b.install(e, shift, owned=3 << 2 * e, rotation=2 * e, limit=2**31)
                await b.start(e)
        else:
            _, device, out, source, i2c = await gateway(b)
            tasks = [cocotb.start_soon(traffic(i2c)), cocotb.start_soon(feed(source))]
        await b.send(record_frames(0xfff, circular=True))
        running = 0x1111
        if engines == "three protocols":
            b.watchers, b.drivers = [], {"i2c": (0, 0)}   # SPI and UART devices unplugged.
            b.dut.rst_n.value = 0
            for t in tasks:
                t.cancel()
            await b.cycles(5)
            b.dut.rst_n.value = 1
            await b.cycles(5)
            await b.install(0, i2c_memory(0x50), owned=0x81, open_drain=0x81, limit=2**31)
            loop = ["DIR 3", "a:", "SET 1", "SET 2", "JMP a"]
            await b.install(1, loop, owned=0x06, rotation=1, limit=2**31)
            await b.install(2, loop, owned=0x18, rotation=3, limit=2**31)
            for e in range(3):
                await b.start(e)
            await b.send([select(0), *(data_write(a, a) for a in range(32))])
            tasks = [cocotb.start_soon(traffic(i2c))]
            await b.send(record_frames(0xfff, circular=True))
            running = 0x0111
        for k, phase in enumerate(PHASES):
            await b.send(task_packets(0, k + 1, k + 1, k + 1, 20, 0, trigger == "ready", packed=True))
            if trigger == "ready":
                await b.step()
                await b.cycles(20)
            assert not b.previous & 1
            assert await b.command(0x1e) & 0xffff == running, "The engines must be running"
            assert await b.command(0x53) >> 31, "The recorder must be running"
            del rises[:]
            events = []
            wait = 40 + (k * 97) % 260
            # The caller runs just after a falling edge, 25 ns before the next rising edge.
            x = (phase + 25) % 50
            cocotb.start_soon(fire(b, 5 if trigger == "ready" else 1, (wait * 50 + x) * 1000, events))
            await host_activity(b, host, b.cycle + wait + 60)
            await b.cycles(8)
            assert len(rises) == 1 and len(events) == 1, (host, phase, rises)
            latency = rises[0] - events[0]
            sampled = latency - (50 - phase) * 1000
            assert await b.command(0x22, 0) == (3 << 16) | (k + 1)
            assert await b.command(0x23, 0) == OK
            rows.append(dict(trigger=trigger, engines=engines, host=host, phase_ns=phase,
                             latency_ns=latency / 1000, after_sample_ns=sampled / 1000))
        part = [r for r in rows[-25:]]
        lat = [r["latency_ns"] for r in part]
        dut._log.info("case %s / %s / host %s: n=%d latency %.0f to %.0f ns, after sample %s", trigger, engines,
                      host, len(part), min(lat), max(lat), sorted({r["after_sample_ns"] for r in part}))
        for t in tasks:
            t.cancel()
        watcher.cancel()
        b.clock_task.cancel()
    Path("multi-latency-trace.json").write_text(json.dumps(rows, indent=1) + "\n")
    assert all(r["after_sample_ns"] == 100 and r["latency_ns"] < 150 for r in rows)

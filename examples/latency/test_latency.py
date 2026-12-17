"""Trigger latency of an accepted task under host load and arbitrary clock phase.

The trigger edge is applied at any point in the clock period, and the output
edge is timed on the pin. Tasks are accepted first and their output is free.
"""
import json
import os
from pathlib import Path
import cocotb
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time
from test_event import Board, OK, BAD_PACKET, SLOT_OCCUPIED, firmware
from event_host import task_packets
from forg_loader import packet
from i2c_peer import Peer

PERIOD = 50_000  # ps
PHASES = range(1, 50, 2)  # ns from the previous rising clock edge
BUSY_NS = (0, 250, 500, 1000, 1500, 2000)


class Host(Board):
    """The host can stop for a given time, in any part of a frame."""
    freeze_at = None
    freeze = 0

    async def cycles(self, n=1):
        for _ in range(n):
            await super().cycles(1)
            if self.freeze_at is not None and self.cycle >= self.freeze_at:
                self.freeze_at = None
                await super().cycles(self.freeze)


async def watch(dut, rises):
    last = 0
    while True:
        await dut.uo_out.value_change
        v = dut.uo_out.value
        now = int(v) & 1 if v.is_resolvable else last
        if now and not last:
            rises.append(int(get_sim_time("ps")))
        last = now


async def fire(b, pin, delay, hold, out):
    await Timer(delay, unit="ps")
    out.append(int(get_sim_time("ps")))
    b.inputs |= 1 << pin
    b.dut.ui_in.value = b.inputs
    await Timer(hold * PERIOD, unit="ps")
    b.inputs &= ~(1 << pin)
    b.dut.ui_in.value = b.inputs


async def activity(b, host, until):
    """What the host does until the given cycle."""
    n = 0
    while b.cycle < until:
        if host == "silent":
            await b.cycles(1)
        elif host == "bad frames":
            bad = bytearray(packet(0x16))
            bad[-1] ^= 0x5a
            await b.frame(bytes(bad))
        elif host == "new tasks":
            # Far-future tasks for the same and the other output.
            slot = n % 3 + 1
            for f in task_packets(slot, 0x500 + n, 10**6 + n, 10**6 + n, 9, n & 1, packed=True):
                await b.frame(f)
                if b.cycle >= until:
                    break
            n += 1
        else:
            await b.frame(packet(0x16))


GROUPS = {"busy": [("encoder", "polling", x) for x in BUSY_NS],
          "load": [("encoder", "silent", 0), ("encoder", "bad frames", 0), ("encoder", "new tasks", 0),
                   ("encoder", "polling, I2C stalled", 0), ("ready", "silent", 0), ("ready", "polling", 0)]}


@cocotb.test()
async def trigger_latency_is_bounded(dut):
    group = os.environ.get("LATENCY_GROUP", "busy")
    rows = []
    rises = []
    watcher = cocotb.start_soon(watch(dut, rises))
    for trigger, host, busy in GROUPS[group]:
        stalled = "stalled" in host
        peer = Peer() if stalled else None
        if peer:
            peer.hang_on_fall = True
        b = Host(dut, peer)
        await b.initialize()
        position = 0
        if stalled:
            assert await b.command(0x17, 0, 0x81) == OK
            await b.load(firmware("i2c_probe.asm"))
            for i, v in enumerate((40_000_000).to_bytes(4, "little")):
                assert await b.command(0x15, i, v) == OK
            assert await b.command(0x14) == OK
            await b.cycles(7000)
            assert peer.stuck_scl and b.previous & 8
        for k, phase in enumerate(PHASES):
            if host == "new tasks":
                await b.initialize()
                position = 0
            ready = trigger == "ready"
            await b.send(task_packets(0, k + 1, position + 1, position + 1, 20, 0, ready, packed=True))
            if ready:  # Position first, then the ready input decides.
                await b.step()
                await b.cycles(20)
            assert not b.previous & 1
            del rises[:]
            events = []
            # Move the trigger through the host frame as well as the clock.
            wait = 40 + (k * 97) % 260
            if host == "new tasks":  # Sweep across the clock that commits another task.
                wait = 298 * len(task_packets(1, 1, 1, 1, 1, 0, packed=True)) + k - 12
            x = (phase - 25) % 50
            start = b.cycle
            cocotb.start_soon(fire(b, 5 if ready else 1, (wait * 50 + x) * 1000, 10, events))
            if busy:
                b.freeze_at, b.freeze = start + wait, busy // 50
            await activity(b, host, start + wait + 60 + busy // 50)
            b.freeze_at = None
            await b.cycles(8)
            position += 1
            assert len(rises) == 1 and len(events) == 1, (host, phase, rises)
            latency = rises[0] - events[0]
            sampled = latency - (50 - phase) * 1000
            if host == "new tasks":
                await b.frame(packet(0))
                assert await b.command(0x22, 1) >> 16 == 1, "The other task is accepted"
            else:
                assert await b.command(0x22, 0) == (3 << 16) | (k + 1)
                assert await b.command(0x24, 0) == position
                assert await b.command(0x23, 0) == OK
            if stalled:
                assert b.previous & 8, "The program must still be waiting"
            rows.append(dict(trigger=trigger, host=host, busy_ns=busy, phase_ns=phase,
                             latency_ns=latency / 1000, after_sample_ns=sampled / 1000))
        part = [r for r in rows if (r["trigger"], r["host"], r["busy_ns"]) == (trigger, host, busy)]
        lat = [r["latency_ns"] for r in part]
        dut._log.info("case %s / %s / busy %s ns: n=%d latency %.0f to %.0f ns, after sample %s", trigger, host, busy,
                      len(part), min(lat), max(lat), sorted({r["after_sample_ns"] for r in part}))
    watcher.cancel()
    Path("latency-trace.json").write_text(json.dumps(rows, indent=1))
    assert all(r["after_sample_ns"] == 100 and r["latency_ns"] < 150 for r in rows)

#!/usr/bin/env python3
"""Host frames for the multi-engine chip: engine selection, pins, data memory, recorder."""
from event_host import program_packets
from forg_loader import packet

FAILED = (3, 4)
SIGNALS = [f"uio{i}" for i in range(8)] + ["camera", "reject", "encoder", "ready"]


def select(engine):
    return packet(0x18, engine)


def pin_map(owned, rotation=0):
    """Claim package pins. Program pin p drives package pin (p + rotation) % 8."""
    return packet(0x19, rotation, owned)


def setup_frames(engine, words, *, owned, rotation=0, open_drain=0, limit=20000):
    """Select an engine, assign its pins and load its program. It stays selected."""
    return [select(engine), pin_map(owned, rotation), packet(0x17, 0, open_drain),
            *(packet(0x15, i, v) for i, v in enumerate(limit.to_bytes(4, "little"))),
            *program_packets(words)]


def data_write(address, value, bank=0):
    return packet(0x1a + bank, address, value)


def data_read(address, bank=0):
    return packet(0x1c + bank, address)


def data_value(response, address, bank=0):
    """Decode a data read. None means the engine was using its memory: read again."""
    if response == 0xA5000004:
        return None
    if response >> 8 != (0xD0 | bank) << 16 | address << 8:
        raise ValueError(f"unexpected data reply {response:08x}")
    return response & 255


def record_frames(mask=0xfff, *, circular=False, stop_on_failure=False):
    return [packet(0x50, mask >> 8, mask & 255), packet(0x51, 0, circular | stop_on_failure << 1)]


def record_status(response):
    return dict(running=bool(response >> 31), stopped_by_failure=bool(response >> 30 & 1),
                count=response >> 8 & 511, index=response & 255)


def record_order(status):
    """Memory addresses from the oldest to the newest entry."""
    return [(status["index"] - status["count"] + i) % 256 for i in range(status["count"])]


def decode_record(entries):
    """(clock, signals) pairs. A forced entry every 2^20 clocks resolves the wrap."""
    out, base, last = [], 0, -1
    for entry in entries:
        t = entry >> 12
        if t <= last:
            base += 1 << 20
        last = t
        out.append((base + t, entry & 0xfff))
    return out

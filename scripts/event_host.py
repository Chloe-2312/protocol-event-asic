#!/usr/bin/env python3
"""Encode program uploads and task submissions for the event-control SPI port."""

import argparse
import struct
from pathlib import Path

from forg_firmware import assemble
from forg_loader import packet


def program_packets(words):
    if not 1 <= len(words) <= 256 or any(not 0 <= word <= 0xFFFF for word in words):
        raise ValueError("expected 1 to 256 16-bit instructions")
    frames = [packet(0x10)]
    for address, word in enumerate(words):
        frames.append(packet(0x11, address, word & 0xFF))
        frames.append(packet(0x12, address, word >> 8))
    return frames + [packet(0x13)]


def task_packets(slot, task_id, target, latest, width, output, require_ready=False):
    if not 0 <= slot < 4 or output not in (0, 1):
        raise ValueError("slot must be 0 to 3 and output must be 0 or 1")
    if not 1 <= width <= 0xFFFFFFFF:
        raise ValueError("pulse width must be a positive 32-bit cycle count")
    if ((latest - target) & 0xFFFFFFFF) >= (1 << 31):
        raise ValueError("the position window must span less than half the counter range")
    flags = output | (int(require_ready) << 1)
    fields = struct.pack("<HIIIB", task_id, target, latest, width, flags)
    return [packet(0x20, index, value) for index, value in enumerate(fields)] + [packet(0x21, slot)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    program = commands.add_parser("program", help="assemble and stage a protocol program")
    program.add_argument("assembly", type=Path)
    task = commands.add_parser("task", help="stage and submit a position-triggered pulse")
    for field in ("slot", "task_id", "target", "latest", "width", "output"):
        task.add_argument(field, type=int)
    task.add_argument("--require-ready", action="store_true")
    args = parser.parse_args()
    if args.mode == "program":
        frames = program_packets(assemble(args.assembly.read_text(), depth=256, pad=False))
    else:
        frames = task_packets(args.slot, args.task_id, args.target, args.latest,
                              args.width, args.output, args.require_ready)
    for frame in frames + [packet(0)]:  # A final NOP clocks out the last response.
        print(frame.hex(" "))


if __name__ == "__main__":
    main()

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


def task_packets(slot, task_id, target, latest, width, output, require_ready=False, *,
                 packed=False, insert_at=None, parent=None, on_failure=False):
    if not 0 <= slot < 4 or output not in (0, 1):
        raise ValueError("slot must be 0 to 3 and output must be 0 or 1")
    if not 1 <= width <= 0xFFFFFFFF:
        raise ValueError("pulse width must be a positive 32-bit cycle count")
    if ((latest - target) & 0xFFFFFFFF) >= (1 << 31):
        raise ValueError("the position window must span less than half the counter range")
    flags = output | (int(require_ready) << 1)
    if parent is not None:
        if not 0 <= parent < 4 or parent == slot:
            raise ValueError("parent must be a different valid slot")
        flags |= 16 | (parent << 2) | (int(on_failure) << 5)
    elif on_failure:
        raise ValueError("a failure branch requires a parent")
    fields = struct.pack("<HIIIB", task_id, target, latest, width, flags)
    if packed:
        padded = fields + b"\x00"
        frames = [packet(0x40 + index // 2, padded[index], padded[index + 1])
                  for index in range(0, len(padded), 2)]
    else:
        frames = [packet(0x20, index, value) for index, value in enumerate(fields)]
    if insert_at is not None and not 0 <= insert_at < 4:
        raise ValueError("insertion index must be 0 to 3")
    return frames + [packet(0x21, slot, 0 if insert_at is None else insert_at + 1)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    program = commands.add_parser("program", help="assemble and stage a protocol program")
    program.add_argument("assembly", type=Path)
    task = commands.add_parser("task", help="stage and submit a position-triggered pulse")
    for field in ("slot", "task_id", "target", "latest", "width", "output"):
        task.add_argument(field, type=int)
    task.add_argument("--require-ready", action="store_true")
    task.add_argument("--insert-at", type=int, help="priority index on a policy 4 chip")
    task.add_argument("--parent", type=int)
    task.add_argument("--on-failure", action="store_true")
    task.add_argument("--packed", action="store_true",
                      help="use the opt-in packed-upload experiment")
    step = commands.add_parser("step", help="set nominal clocks per encoder step on an empty scheduler")
    step.add_argument("cycles", type=int)
    arm = commands.add_parser("arm", help="repeat four pending actions with a common position stride")
    arm.add_argument("count", type=int, choices=range(2,9))
    arm.add_argument("stride", type=int)
    commands.add_parser("summary", help="read four slot states, three bits per slot")
    history = commands.add_parser("history", help="read batch states, or one slot's start position")
    history.add_argument("index", type=int, choices=range(8))
    history.add_argument("--slot", type=int, choices=range(4))
    commands.add_parser("clear", help="release completed batch history before releasing slots")
    release = commands.add_parser("release", help="release one terminal slot")
    release.add_argument("slot", type=int, choices=range(4))
    args = parser.parse_args()
    if args.mode == "program":
        frames = program_packets(assemble(args.assembly.read_text(), depth=256, pad=False))
    elif args.mode == "step":
        if not 0 <= args.cycles <= 65535:
            parser.error("step must be between 0 and 65535 clocks")
        frames = [packet(0x25, args.cycles >> 8, args.cycles & 255)]
    elif args.mode == "arm":
        if not 1 <= args.stride <= 255:
            parser.error("stride must be between 1 and 255 encoder positions")
        frames = [packet(0x27, args.count, args.stride)]
    elif args.mode == "summary":
        frames = [packet(0x26)]
    elif args.mode == "history":
        frames = [packet(0x28, args.index) if args.slot is None
                  else packet(0x29, args.index, args.slot)]
    elif args.mode == "clear":
        frames = [packet(0x2a)]
    elif args.mode == "release":
        frames = [packet(0x23, args.slot)]
    else:
        frames = task_packets(args.slot, args.task_id, args.target, args.latest,
                              args.width, args.output, args.require_ready, packed=args.packed,
                              insert_at=args.insert_at, parent=args.parent, on_failure=args.on_failure)
    for frame in frames + [packet(0)]:  # A final NOP clocks out the last response.
        print(frame.hex(" "))


if __name__ == "__main__":
    main()

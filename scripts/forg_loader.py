#!/usr/bin/env python3
"""Encode CRC-protected SPI frames; no board I/O is performed."""
import argparse


def crc8(data):
    c=0
    for b in data:
        c^=b
        for _ in range(8):c=((c<<1)^(0x07 if c&0x80 else 0))&255
    return c


def crc16(data):
    c=0xFFFF
    for b in data:
        c^=b<<8
        for _ in range(8):c=((c<<1)^(0x1021 if c&0x8000 else 0))&65535
    return c


def packet(command,address=0,data=0):
    raw=bytes((command,address,data))
    return raw+bytes((crc8(raw),))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        assert len(packet(0x00)) == 4
        assert len(packet(0x10, 1, 2)) == 4
        print("SPI packet helpers passed")

if __name__=='__main__':main()

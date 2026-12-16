#!/usr/bin/env python3
"""Generate assembly for the frozen 20 MHz engine. No protocol-specific opcodes."""
import argparse

FCLK = 20_000_000


def delay(clocks):
    """WAIT n costs n+1 clocks, including issue."""
    assert clocks >= 0
    while clocks:
        n = min(256, clocks)
        yield f"WAIT {n-1}"
        clocks -= n


def uart_rx(baud=115200):
    """One idle-high, LSB-first 8N1 frame on UIO0. Return R1 or framing FAULT."""
    if baud not in (9600, 57600, 115200):
        raise ValueError("select 9600, 57600 or 115200 baud")
    bit = round(FCLK / baud)
    return [
        f"; UART RX {baud} baud on UIO0, 8N1. Read R1 on completion.",
        "DIR 0", "MOVI R3, 8",
        "; Arm only after observing idle. Recheck a candidate start at its midpoint.",
        "idle:", "READ R0", "ANDI R0, 1", "JNZ R0, start", "JMP idle",
        "start:", "READ R0", "ANDI R0, 1", "JNZ R0, start",
        *delay(bit // 2 - 3),
        "READ R0", "ANDI R0, 1", "JNZ R0, start", *delay(bit - 3),
        "; The two data paths have the same instruction count.",
        "data:", "READ R0", "SHR R1", "ANDI R0, 1", "JNZ R0, one",
        "JMP next", "one:", "ADDI R1, 128", "next:",
        "ADDI R3, 255", *delay(bit - 7), "JNZ R3, data",
        "READ R0", "ANDI R0, 1", "JNZ R0, valid", "FAULT", "valid:", "HALT",
    ]


def spi(mode=0, tx=0xa6):
    """Single MSB-first controller transfer at FCLK/40. MISO sampled into R1."""
    if mode not in range(4) or tx not in range(256):
        raise ValueError("choose mode 0..3 and an 8-bit transmit value")
    polarity, phase = divmod(mode, 2)
    idle = polarity << 1
    setup = (polarity ^ phase) << 1
    # For CPHA=0 the first data bit is set before the first edge. For
    # CPHA=1 the first transition sets data and the final sample restores idle.
    return [
        f"; SPI mode {mode}, 500 kHz, MOSI/SCK/MISO/CS_n = UIO0/1/2/3.",
        f"SET {8+idle}", "DIR 11", "WAIT 7", f"SET {idle}",
        f"MOVI R0, {tx}", "MOVI R3, 8", "JMP prepare",
        "bit:", "SHL R0",
        "prepare:", "MOV R2, R0", "ANDI R2, 128", "JNZ R2, one",
        "JMP ready", "one:", "MOVI R2, 1", "ready:",
        f"ADDI R2, {setup}", "OUT R2", "WAIT 17",
        f"ADDI R2, {254 if setup else 2}", "OUT R2",
        "; Sample the synchronized input after the sampling edge.",
        "WAIT 1", "READ R2", "SHL R1", "ANDI R2, 4", "JNZ R2, high",
        "JMP advance", "high:", "ADDI R1, 1", "advance:",
        "ADDI R3, 255", "WAIT 3", "JNZ R3, bit",
        *([] if phase else ["WAIT 5", f"SET {idle}"]),
        "WAIT 7", f"SET {8+idle}", "WAIT 7", "HALT",
    ]


def i2c(address=0x50, register=0x12, *, data=None, count=2, khz=100):
    """7-bit register write or combined register read, controller on UIO7/0."""
    if address not in range(8, 0x78) or register not in range(256):
        raise ValueError("use a non-reserved 7-bit address and an 8-bit register")
    if khz not in (100, 400):
        raise ValueError("choose 100 or 400 kHz")
    if data is None:
        if count not in (1, 2):
            raise ValueError("read one or two bytes")
    elif len(data) not in (1, 2) or any(b not in range(256) for b in data):
        raise ValueError("write one or two bytes")
    # Repeated START uses the same high phase. Keep at least 4.7 us at 100 kHz.
    lo, hi = {100: (100, 100), 400: (30, 20)}[khz]
    p = [f"; I2C {khz} kHz. Set open-drain mask 0x81 before starting.",
         "; Wait for SCL and SDA high. The host budget bounds every wait.",
         "SET 129", "DIR 129", "idle:", "READ R3", "ANDI R3, 129",
         "ADDI R3, 127", "JNZ R3, idle", *delay(lo),
         "SET 128", *delay(hi-1), "SET 0"]

    def high(tag, tail):
        # Allow two synchronizer stages, then poll the resolved bus, not our
        # output value. Each extra polling iteration adds four chip clocks.
        p.extend(["WAIT 1", f"{tag}_poll:", "READ R3", "ANDI R3, 128",
                  f"JNZ R3, {tag}_high", f"JMP {tag}_poll", f"{tag}_high:",
                  *delay(hi-5-tail)])

    def send(tag, value, after_ack=False):
        # Shift a bit-reversed constant so the MSB appears first on SDA.
        p.extend([f"; Transmit 0x{value:02X} and check the ninth bit.",
                  f"MOVI R0, {int(f'{value:08b}'[::-1], 2)}", "MOVI R1, 8"])
        if not after_ack:
            p.append("NOP")
        p.extend([f"{tag}:", "MOV R2, R0", "ANDI R2, 1", "OUT R2",
                  *delay(lo-8), "ADDI R2, 128", "OUT R2"])
        high(tag, 2)
        p.extend(["ADDI R2, 128", "OUT R2", "SHR R0", "ADDI R1, 255",
                  f"JNZ R1, {tag}", "SET 1", *delay(lo-5), "SET 129"])
        high(tag+"_ack", 3)
        p.extend(["READ R3", "ANDI R3, 1", "SET 1", "JNZ R3, nack"])

    def receive(tag, dest, last):
        p.extend(["MOVI R1, 8", "NOP", f"{tag}:", *delay(lo-4), "SET 129"])
        high(tag, 6)
        p.extend([f"SHL {dest}", "READ R3", "ANDI R3, 1", f"JNZ R3, {tag}_one",
                  f"JMP {tag}_done", f"{tag}_one:", f"ADDI {dest}, 1", f"{tag}_done:",
                  "SET 1", "ADDI R1, 255", "NOP", f"JNZ R1, {tag}",
                  "; NACK final byte" if last else "; ACK to request next byte",
                  f"SET {int(last)}", *delay(lo-5), f"SET {128+int(last)}"])
        high(tag+"_reply", 1)
        # After the ACK falling edge release SDA during SCL low, before
        # the target sets the next MSB. A high first bit must also work.
        p.extend([f"SET {int(last)}", "SET 1"])

    send("address_w", address << 1)
    send("register", register, True)
    if data is not None:
        for i, byte in enumerate(data):
            send(f"write{i}", byte, True)
    else:
        p.extend(["; Repeated START, no intervening STOP.", *delay(lo-2), "SET 129"])
        high("restart", 1)
        p.extend(["SET 128", *delay(hi-1), "SET 0"])
        send("address_r", address << 1 | 1)
        for i in range(count):
            receive(f"read{i}", ("R0", "R2")[i], i == count-1)
    # R1 indicates whether the last target ACK was missing.
    p.extend(["MOVI R1, 0", "JMP stop", "nack:", "MOVI R1, 1", "NOP",
              "stop:", "SET 0", *delay(lo-5), "SET 128"])
    high("stop", 1)
    p.extend(["SET 129", *delay(lo), "JNZ R1, failed", "HALT", "failed:", "FAULT"])
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="protocol", required=True)
    uart = cmd.add_parser("uart-rx")
    uart.add_argument("--baud", type=int, default=115200)
    bus = cmd.add_parser("spi")
    bus.add_argument("--mode", type=int, required=True)
    auto = lambda s: int(s, 0)
    bus.add_argument("--tx", type=auto, default=0xa6)
    sensor = cmd.add_parser("i2c")
    sensor.add_argument("--address", type=auto, default=0x50)
    sensor.add_argument("--register", type=auto, default=0x12)
    sensor.add_argument("--khz", type=int, default=100)
    op = sensor.add_mutually_exclusive_group(required=True)
    op.add_argument("--read", type=int, dest="count")
    op.add_argument("--write", nargs="+", type=auto, dest="data")
    args = vars(parser.parse_args())
    generate = {"uart-rx": uart_rx, "spi": spi, "i2c": i2c}[args.pop("protocol")]
    try:
        print("\n".join(generate(**args)))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

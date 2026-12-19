"""Pin-level tests of the four engines, data memory, mailboxes and recorder."""
import json
import random
from pathlib import Path
import cocotb
from multi_bench import (Chip, I2cPort, OK, SpiDevice, UartMonitor, UartSender, words)
from forg_loader import packet
from i2c_bus import I2cController, Monitor
from multi_host import (data_read, data_value, data_write, decode_record, pin_map, record_frames,
                        record_order, record_status, select, setup_frames)
from stream_programs import (i2c_memory, spi_stream, uart_memory_tx, uart_stream_rx, uart_stream_tx)

BAD_COMMAND, BAD_ARGUMENT, BUSY = OK + 2, OK + 3, OK + 4
RUN, DONE, FAULT, TIMEOUT = 1, 2, 3, 4
results = {}


def save(name, value):
    results[name] = value
    Path("multi-trace.json").write_text(json.dumps(results, indent=1) + "\n")


async def peek(b, address, bank=0):
    while True:
        v = data_value(await b.command(*data_read(address, bank)[:3]), address, bank)
        if v is not None:
            return v


async def read_record(b):
    s = record_status(await b.command(0x53))
    assert not s["running"]
    entries = [await b.command(0x54, i) for i in record_order(s)]
    return s, decode_record(entries)


@cocotb.test()
async def selection_and_pin_ownership(dut):
    b = Chip(dut)
    await b.begin()
    assert await b.command(0x1e, 1) == 0x000000FF, "Engine 0 owns all pins after reset"
    assert await b.command(0x18, 4) == BAD_ARGUMENT
    await b.send([select(1)])
    assert await b.command(0x19, 0, 0x10) == BAD_ARGUMENT, "Pin 4 still belongs to engine 0"
    assert await b.command(0x19, 8, 0) == BAD_ARGUMENT
    drive = ["DIR 255", "SET 170", "loop:", "JMP loop"]
    await b.install(0, drive, owned=0x0f)
    await b.install(1, drive, owned=0x30)
    await b.install(2, drive, owned=0xc0, rotation=1)
    await b.start(0)
    assert b.oe == 0x0f and b.out == 0x0a
    await b.start(1)
    await b.start(2)
    assert b.oe == 0xff and b.out == (0x0a | 0x20 | 0x55 & 0xc0)
    assert b.previous >> 3 & 1 and b.previous >> 5 == 0b011
    assert await b.command(0x19, 0, 0xc0) == BUSY, "A running engine keeps its pins"
    await b.send([select(3)])
    for pin in range(8):
        assert await b.command(0x19, 0, 1 << pin) == BAD_ARGUMENT
    assert await b.command(0x1e, 0) == (3 << 16) | 0x0111
    assert await b.command(0x1e, 1) == 0x00C0300F
    await b.cycles(20000)
    assert b.oe == 0 and await b.command(0x1e, 0) & 0xfff == 0x444, "Every engine has its own run limit"


@cocotb.test()
async def extended_instructions(dut):
    b = Chip(dut)
    await b.begin()
    # Reserved encodings, an engine talking to itself.
    await b.send([select(1)])
    for word in (0xF001, 0xF014, 0xF024, 0xF034, 0xF044, 0xF051, 0xF0ff, 0xF031, 0xF041, 0xF060, 0xF56f, 0xF170):
        await b.send([select(1), *setup_frames(1, [0xF000, word, 0xD000], owned=0)])
        await b.start(1)
        assert (await b.state(1))[0] == FAULT, hex(word)
    # Old NOP words with unused register fields still do nothing.
    await b.send(setup_frames(1, [0xFF00, 0xF500, 0xD000], owned=0))
    await b.start(1)
    assert (await b.state(1))[0] == DONE
    # Fill both banks, then read back through the host and through LD.
    await b.install(1, ["fill:", "MOV R1, R0", "SHL R1", "ADDI R1, 3", "ST [R0], R1", "ADDI R1, 91",
                        "ST [R0+], R1, 1", "JNZ R0, fill", "HALT"], owned=0)
    await b.start(1)
    await b.cycles(2000)
    assert (await b.state(1))[0] == DONE
    for a in (0, 1, 77, 128, 255):
        assert await peek(b, a) == (2 * a + 3) & 255
        assert await peek(b, a, 1) == (2 * a + 94) & 255
    await b.send([data_write(77, 0xc3), data_write(78, 0x3c, 1)])
    await b.install(1, ["MOVI R2, 77", "LD R0, [R2+]", "LD R1, [R2], 1", "LD R2, [R2+]", "HALT"], owned=0)
    await b.start(1)
    assert [(await b.state(1, r))[1] for r in range(3)] == [0xc3, 0x3c, (2 * 78 + 3) & 255]
    # Mailbox flags, then a blocked PUT that ends at the run limit.
    await b.install(2, ["MOVI R0, 90", "PUT 1, R0", "CHK R1", "PUT 1, R0", "HALT"], owned=0, limit=3000)
    await b.start(2)
    await b.install(1, ["CHK R1", "HALT"], owned=0)
    await b.start(1)
    assert (await b.state(1, 1))[1] == 0b0100
    assert (await b.state(2, 1)) == (TIMEOUT, 0b0010_0000)
    await b.install(1, ["GET R0, 2", "CHK R1", "HALT"], owned=0)
    await b.start(1)
    assert await b.state(1) == (DONE, 90) and await b.state(1, 1) == (DONE, 0)
    # A restarted sender drops its unread byte.
    await b.start(2)
    await b.cycles(3000)
    assert (await b.state(2))[0] == TIMEOUT
    await b.install(1, ["CHK R1", "HALT"], owned=0)
    await b.start(1)
    assert (await b.state(1, 1))[1] == 0b0100
    await b.install(2, ["HALT"], owned=0)
    await b.start(2)
    await b.start(1)
    assert (await b.state(1, 1))[1] == 0


@cocotb.test()
async def host_shares_memory_with_a_busy_program(dut):
    b = Chip(dut)
    await b.begin()
    # The program copies a block from bank 0 to bank 1 without pause.
    await b.install(0, ["again:", "MOVI R0, 0", "MOVI R3, 64", "copy:", "LD R1, [R0]", "ST [R0+], R1, 1",
                        "ADDI R3, 255", "JNZ R3, copy", "JMP again"], owned=0, limit=3_000_000)
    rng = random.Random(5)
    model = [rng.randrange(256) for _ in range(64)]
    await b.send([data_write(a, v) for a, v in enumerate(model)])
    await b.start(0)
    retries = 0
    for k in range(60):
        a, v = rng.randrange(64), rng.randrange(256)
        await b.send([data_write(a, v)])
        model[a] = v
        await b.cycles(400 + k)
        a = rng.randrange(64)
        r = data_value(await b.command(*data_read(a, 1)[:3]), a, 1)
        retries += r is None
        assert r is None or r == model[a]
    assert (await b.state(0))[0] == RUN
    assert [await peek(b, a, 1) for a in range(64)] == model
    dut._log.info("case shared memory: 124 reads and 60 writes during a copy loop, %d retries", retries)
    save("shared_memory", dict(writes=60, reads=124, retries=retries))


@cocotb.test()
async def one_image_drives_four_uarts(dut):
    b = Chip(dut)
    await b.begin()
    bit, rng = 40, random.Random(7)
    await b.send([pin_map(0)])
    messages = [[rng.randrange(256) for _ in range(n)] for n in (256, 200, 150, 100)]
    monitors = []
    for e, message in enumerate(messages):
        pin = 2 * e + 1
        size = await b.install(e, uart_memory_tx(len(message), bit), owned=1 << pin, rotation=2 * e, limit=10**6)
        await b.send([data_write(a, v) for a, v in enumerate(message)])
        monitors.append(UartMonitor(pin, bit))
    b.watchers += monitors
    for e in range(4):
        await b.start(e)
    assert b.previous >> 3 & 1 and b.previous >> 5 == 7, "All four run together"
    while b.previous & 0b11101000:
        await b.cycles(100)
    for m, message in zip(monitors, messages):
        assert m.data == message
    dut._log.info("case four UARTs: one %d-word image, %s bytes", size, [len(m) for m in messages])
    save("four_uarts", dict(words=size, bytes=[len(m) for m in messages]))


@cocotb.test()
async def i2c_memory_serves_long_transfers(dut):
    for khz, lo, hi in ((100, 100, 100), (400, 30, 20)):
        b = Chip(dut)
        await b.begin()
        size = await b.install(0, i2c_memory(0x50, stretch=khz == 400), owned=0x81, open_drain=0x81, limit=10**7)
        rng = random.Random(khz)
        content = [rng.randrange(256) for _ in range(256)]
        await b.send([data_write(a, v) for a, v in enumerate(content)])
        await b.start(0)
        port = I2cPort(b)
        port.external = (0, 0)
        model = I2cController(port, lo, hi)
        monitor = Monitor()
        b.watchers.append(monitor.see)
        acks, got = await model.transfer(0x50, 0, count=256 if khz == 400 else 40)
        assert all(acks) and got == content[:len(got)], (khz, acks, " ".join(monitor.text)[:200])
        block = [rng.randrange(256) for _ in range(20)]
        acks, _ = await model.transfer(0x50, 0xf6, data=block)   # Wraps at 256.
        assert all(acks) and len(acks) == 22
        for i, v in enumerate(block):
            content[(0xf6 + i) % 256] = v
        acks, got = await model.transfer(0x50, 0xf0, count=32)
        assert got == (content * 2)[0xf0:0xf0 + 32]
        acks, _ = await model.transfer(0x51, 0, count=1)
        assert acks == [False]
        # The host changes a register while the program runs, as a live sensor would.
        await b.send([data_write(0x12, 0xe7)])
        content[0x12] = 0xe7
        acks, got = await model.transfer(0x50, 0x12, count=1)
        assert got == [0xe7]
        assert [await peek(b, a) for a in (0xf6, 0xff, 0, 9)] == [content[a] for a in (0xf6, 0xff, 0, 9)]
        assert (await b.state(0))[0] == RUN
        dut._log.info("case I2C memory %d kHz: %d words, %d bus items", khz, size, len(monitor.text))
        b.clock_task.cancel()
        save(f"i2c_memory_{khz}", dict(words=size, bus=" ".join(monitor.text)))


async def gateway(b):
    """UART in (pin 5) to SPI (pins 1-4) to UART out (pin 6), beside an I2C memory (pins 7, 0)."""
    size = [await b.install(0, i2c_memory(0x50), owned=0x81, open_drain=0x81, limit=2**31),
            await b.install(1, uart_stream_rx(2), owned=0x20, rotation=5, limit=2**31),
            await b.install(2, spi_stream(0, 1, 3), owned=0x1e, rotation=1, limit=2**31),
            await b.install(3, uart_stream_tx(2), owned=0x40, rotation=5, limit=2**31)]
    await b.send([select(0), *(data_write(a, a ^ 0x5a) for a in range(32))])
    device, out, source = SpiDevice(b, 1, 2, 3, 4), UartMonitor(6), UartSender(b, 5)
    port = I2cPort(b)
    port.external = (0, 0)
    for e in (3, 2, 1, 0):
        await b.start(e)
    b.watchers += [device, out]
    return size, device, out, source, I2cController(port, 100, 100)


@cocotb.test()
async def four_protocols_and_a_gateway(dut):
    b = Chip(dut)
    await b.begin()
    size, device, out, source, i2c = await gateway(b)
    message = list(b"protocol gateway") + [0, 255, 0x55, 0xaa]
    sender = cocotb.start_soon(source.send(message))
    reads = 0
    while not sender.done():
        a = reads % 24
        acks, got = await i2c.transfer(0x50, a, count=4)
        assert all(acks) and got == [(a + k) ^ 0x5a for k in range(4)]
        reads += 1
    await b.cycles(6000)
    assert device.received == message
    assert out.data == [0xff] + [v ^ 0xff for v in message[:-1]]
    assert await b.command(0x1e, 0) & 0xffff == 0x1111
    dut._log.info("case gateway: %d bytes, %d I2C reads alongside, words %s", len(message), reads, size)
    save("gateway", dict(words=size, bytes=len(message), i2c_reads=reads))


@cocotb.test()
async def recorder_matches_the_wires(dut):
    b = Chip(dut)
    await b.begin()
    size, device, out, source, i2c = await gateway(b)
    b.log = []
    await b.submit(0, 1, 1, 1, 200, 0)
    await b.send(record_frames(0xfff))
    await b.cycles(50)
    sender = cocotb.start_soon(source.send([0xa5, 0x3c]))
    await b.step()
    assert await b.command(0x54) == BUSY
    for _ in range(6):
        await i2c.transfer(0x50, 3, count=2)
    await sender
    s, trace = await read_record(b)
    assert s["count"] == 256 and not s["stopped_by_failure"]
    # Align on the first change, then every later change must agree to the clock.
    log = b.log
    first = next(i for i, (_, v) in enumerate(log) if v == trace[1][1] and log[i - 1][1] == trace[0][1]
                 and [x[1] for x in log[i:i + 20]] == [x[1] for x in trace[1:21]])
    shift = log[first][0] - trace[1][0]
    assert [(t + shift, v) for t, v in trace[1:]] == log[first:first + 255]
    assert any(v & 0x100 for _, v in trace) and any(v & 0x400 for _, v in trace)
    # Keep the latest entries and stop when a program fails.
    b.log = []
    await b.send([select(1), packet(0x10)], BUSY)
    await b.send(record_frames(0x020, circular=True, stop_on_failure=True))
    await source.send([0x55] * 60)
    await source.level(0, 174 * 12)      # A break: no stop bit.
    await source.level(1, 100)
    s, trace = await read_record(b)
    assert s["stopped_by_failure"] and s["count"] == 256
    assert (await b.state(1))[0] == FAULT
    assert trace[-1][1] >> 5 & 1 == 0, "The last entry is the break that caused the fault"
    changes = [b.log[0]]
    for t, v in b.log[1:]:
        if (v ^ changes[-1][1]) & 0x20:
            changes.append((t, v))
    end = max(i for i, (t, v) in enumerate(changes) if not v & 0x20 and changes[i - 1][1] & 0x20)
    assert [t - trace[-1][0] for t, _ in trace[-200:]] == [t - changes[end][0] for t, _ in changes[end - 199:end + 1]]
    dut._log.info("case recorder: 255 changes match the wires, fault capture holds the last 256")
    save("recorder", dict(matched=255, kept_before_fault=s["count"]))

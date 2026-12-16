"""Black-box pin test for firmware added after the 3551ad5 layout."""
import json
from pathlib import Path

import cocotb
from test_event import Board, OK, firmware
from forg_firmware import assemble

CLOCK = 0x10
BUDGET = 2048


class HX711:
    """Drive DOUT from observed clock edges, independent of the program's PC."""

    def __init__(self, sample, ready_after):
        self.sample = sample
        self.ready_after = ready_after
        self.start = self.stop = self.ready = None
        self.rises, self.falls = [], []
        self.data = int(ready_after != 0)

    def tick(self, cycle, busy, oe, out):
        assert oe in (0, CLOCK), "Only the clock may be driven"
        if self.start is None:
            if not busy:
                assert oe == 0
                return self.data
            self.start = cycle
        if not busy:
            assert oe == 0 and len(self.falls) == len(self.rises)
            if self.stop is None:
                self.stop = cycle
            return self.data
        assert self.stop is None
        if self.ready_after is not None and cycle - self.start == self.ready_after:
            self.ready = cycle
            self.data = 0
        high = bool(out & oe & CLOCK)
        if high and len(self.rises) == len(self.falls):
            assert self.ready is not None, "Clock before DOUT ready"
            assert cycle - self.ready >= 2  # T1 >= 100 ns
            if self.falls:
                assert cycle - self.falls[-1] >= 4  # T4 >= 200 ns
            self.rises.append(cycle)
            assert len(self.rises) <= 27
        if not high and len(self.falls) < len(self.rises):
            assert oe == CLOCK, "Clock was released high"
            assert 4 <= cycle - self.rises[-1] <= 1000  # T3 = 0.2 to 50 us
            self.falls.append(cycle)
        if self.rises and cycle - self.rises[-1] == 2:  # Model 100 ns data delay
            n = len(self.rises)
            self.data = (self.sample >> (24 - n)) & 1 if n <= 24 else 1
        return self.data


class ScaleBoard(Board):
    scale = None

    async def cycles(self, n=1):
        if self.scale is None:
            return await super().cycles(n)
        for _ in range(n):
            await super().cycles()
            oe = int(self.dut.uio_oe.value)
            out = int(self.dut.uio_out.value) if oe else 0
            dout = self.scale.tick(self.cycle, bool(self.previous & 8), oe, out)
            # Hold unrelated GPIO inputs high to detect an unmasked READ.
            self.dut.uio_in.value = 0xee | dout | (out & oe)


@cocotb.test()
async def read_scale_without_changing_hardware(dut):
    board = ScaleBoard(dut)
    await board.initialize()
    await board.load(firmware("event_uart_tx.asm"))
    assert await board.command(0x14) == OK
    await board.cycles(1900)
    assert ((await board.command(0x16)) >> 24 & 7) == 2
    # Decode the earlier UART image on UIO1, then replace it without reset.
    start = next(t for t, value, en in board.serial if en and not value and
                 any(u < t and v and e for u, v, e in board.serial))
    bits = [next((v, en) for t, v, en in reversed(board.serial) if t <= start + 87 + i*174)
            for i in range(10)]
    assert bits == [(v, 1) for v in [0, 1, 0, 1, 0, 0, 1, 0, 1, 1]]
    assert await board.command(0x17, 0, 0) == OK
    for i, value in enumerate(BUDGET.to_bytes(4, "little")):
        assert await board.command(0x15, i, value) == OK

    source = Path(__file__).with_name("hx711.asm").read_text()
    assert source.count("MOVI R3, 1") == 1
    rows = []
    position = 0
    for pulses, cases in [
        (25, [(0x123456, 0), (0x800000, 800), (0xffffff, 19), (None, None), (0, 800)]),
        (26, [(0x7fffff, 0)]),
        (27, [(0xa55a81, 800)]),
    ]:
        variant = source.replace("MOVI R3, 1", f"MOVI R3, {pulses - 24}")
        words = assemble(variant, depth=256, pad=False)
        await board.load(words)
        for sample, wait in cases:
            camera = wait is None or wait == 800
            if camera:
                position += 1
                await board.submit(0, position, position, position, 20, 0)
            peer = HX711(sample, wait)
            board.scale = peer
            await board.cycles(5)
            assert await board.command(0x14) == OK
            lag = None
            if camera:
                target = board.cycle + 1
                assert peer.start is not None and peer.ready is None
                await board.step()
            await board.cycles(BUDGET + 10)
            assert peer.stop is not None and int(dut.uio_oe.value) == 0
            if camera:
                rise, fall = board.edges[0][-2:]
                assert rise[1:] == (1, True) and fall[1:] == (0, True)
                lag = rise[0] - target
                assert lag == 2 and fall[0] - rise[0] == 20
                assert peer.ready is None or fall[0] < peer.ready
                assert await board.command(0x24, 0) == position
                assert await board.command(0x23, 0) == OK
            assert len(board.edges[0]) == 2 * position and not board.edges[1]
            responses = [await board.command(0x16, i) for i in range(3)]
            status = 4 if sample is None else 2
            assert all(((r >> 24) & 7) == status for r in responses)
            if sample is None:
                assert not peer.rises and peer.stop - peer.start == BUDGET
            else:
                assert len(peer.rises) == len(peer.falls) == pulses and peer.data == 1
                received = int.from_bytes(bytes(r & 255 for r in responses), "big")
                assert received == sample, (hex(received), hex(sample))
            rows.append(dict(words=len(words), ready_after=wait, data=sample,
                             clocks=len(peer.rises), busy_cycles=peer.stop-peer.start,
                             camera_lag=lag, status=status,
                             high=[b-a for a, b in zip(peer.rises, peer.falls)],
                             low=[b-a for a, b in zip(peer.falls, peer.rises[1:])]))
            board.scale = None
            dut._log.info("Sample %s, pulses %d, busy %d, camera lag %s",
                          sample, len(peer.rises), peer.stop-peer.start, lag)
    Path("hx711-trace.json").write_text(json.dumps(rows, indent=2) + "\n")

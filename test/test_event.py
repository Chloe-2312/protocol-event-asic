"""Pin-level acceptance tests shared by RTL and the Tiny Tapeout gate netlist."""

import sys
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from event_host import program_packets, task_packets
from forg_firmware import assemble
from forg_loader import packet
from i2c_peer import Peer

OK = 0xA5000000
BAD_PACKET = OK + 1
BAD_ARGUMENT = OK + 3
BUSY = OK + 4
BAD_UPLOAD = OK + 5
SLOT_OCCUPIED = OK + 6
INCOMPLETE = OK + 7


class Board:
    def __init__(self, dut, peer=None, *, spi_peer=None, clock_half_ps=25_000):
        self.dut = dut
        self.peer = peer
        self.spi_peer = spi_peer
        self.clock_half_ps = clock_half_ps
        self.cycle = 0
        self.inputs = 4  # Host CS is inactive.
        self.previous = 0
        self.edges = [[], []]
        self.serial = []
        self.previous_serial = (0, 0)

    async def cycles(self, n=1):
        for _ in range(n):
            self.dut.clk.value = 0
            await Timer(self.clock_half_ps, unit="ps")
            self.dut.clk.value = 1
            await Timer(self.clock_half_ps, unit="ps")
            self.cycle += 1
            # Post-route gate models can briefly expose X/Z while an SRAM
            # read or a timing primitive is settling.  Treat an unresolved
            # observable pin as holding its previous sampled value; a real
            # 0/1 transition is still recorded normally.
            output_value = self.dut.uo_out.value
            outputs = int(output_value) if output_value.is_resolvable else self.previous
            for lane in range(2):
                if (outputs ^ self.previous) & (1 << lane):
                    self.edges[lane].append((self.cycle, (outputs >> lane) & 1, bool(outputs & 8)))
            self.previous = outputs
            data_value = self.dut.uio_out.value
            enable_value = self.dut.uio_oe.value
            data = int(data_value) if data_value.is_resolvable else 0
            enables = int(enable_value) if enable_value.is_resolvable else 0
            if self.peer is not None:
                assert data & 0x81 == 0, "Open-drain pins must never drive high"
                scl, sda = self.peer.resolve((enables >> 7) | ((enables & 1) << 1), self.cycle)
                self.dut.uio_in.value = (scl << 7) | sda
            if self.spi_peer is not None:
                self.dut.uio_in.value = self.spi_peer.sample(data, enables) << 2
            serial = (data >> 1 & 1, enables >> 1 & 1)
            if serial != self.previous_serial:
                self.serial.append((self.cycle, *serial))
                self.previous_serial = serial

    async def initialize(self):
        self.dut.rst_n.value = 0
        self.dut.ena.value = 1
        self.dut.ui_in.value = self.inputs
        self.dut.uio_in.value = 0
        await self.cycles(5)
        self.dut.rst_n.value = 1
        await self.cycles(5)

    async def set_pin(self, pin, level, cycles=5):
        mask = 1 << pin
        self.inputs = (self.inputs & ~mask) | (mask if level else 0)
        self.dut.ui_in.value = self.inputs
        await self.cycles(cycles)

    async def step(self, count=1):
        for _ in range(count):
            await self.set_pin(1, True, 4)
            await self.set_pin(1, False, 4)

    async def frame(self, tx, *, encoder_edge=False):
        response = 0
        await self.set_pin(2, False)
        for byte in tx:
            for bit in range(7, -1, -1):
                await self.set_pin(4, bool(byte & (1 << bit)), 4)
                await self.set_pin(3, True, 4)
                response = (response << 1) | ((self.previous >> 2) & 1)
                await self.set_pin(3, False, 1)
            if encoder_edge:
                self.encoder_edge_at = self.cycle + 1
                await self.step()
                encoder_edge = False
        await self.set_pin(2, True)
        return response

    async def command(self, opcode, address=0, data=0):
        await self.frame(packet(opcode, address, data))
        return await self.frame(packet(0))

    async def send(self, frames, last=OK):
        await self.frame(frames[0])
        for frame in frames[1:]:
            assert await self.frame(frame) == OK
        assert await self.frame(packet(0)) == last

    async def load(self, words):
        await self.send(program_packets(words))

    async def submit(self, slot, task_id, target, latest, width, lane, *, ready=False, result=OK):
        await self.send(task_packets(slot, task_id, target, latest, width, lane, ready), result)


def firmware(filename):
    return assemble((ROOT / "firmware" / filename).read_text(), depth=256, pad=False)


class SpiTarget:
    """Mode-0 peer: present MISO on select and falling edges, sample MOSI on rises."""

    def __init__(self, reply):
        self.reply = reply
        self.selected = False
        self.sck = 0
        self.miso = 0
        self.received = []
        self.completed = False

    def sample(self, data, enables):
        if enables == 0:
            assert not self.selected, "Controller must deassert CS before releasing its pins"
            return 0
        assert enables == 0x0B, "Controller must leave the MISO pin undriven"
        sck, cs_n = (data >> 1) & 1, (data >> 3) & 1
        if cs_n:
            assert sck == 0
            if self.selected:
                assert len(self.received) == 8
                self.completed = True
            self.selected = False
        elif not self.selected:
            assert sck == 0 and not self.completed
            self.selected = True
            self.miso = self.reply >> 7
        elif sck and not self.sck:
            self.received.append(data & 1)
        elif self.sck and not sck and len(self.received) < 8:
            self.miso = (self.reply >> (7 - len(self.received))) & 1
        self.sck = sck
        return self.miso


@cocotb.test()
async def camera_pulse_meets_the_same_window_during_a_stall(dut):
    observed = []
    for stalled in (False, True):
        peer = Peer()
        peer.hang_on_fall = stalled
        board = Board(dut, peer)
        await board.initialize()
        assert await board.command(0x17, 0, 0x81) == OK
        await board.load(firmware("i2c_probe.asm"))
        await board.submit(0, 0xA1, 4200, 4204, 200, 0)
        await board.step(4199)
        assert await board.command(0x14) == OK
        await board.cycles(7000)
        assert bool(board.previous & 8) == stalled
        assert peer.stuck_scl == stalled
        assert board.edges == [[], []]
        target_edge = board.cycle + 1
        await board.step()
        await board.cycles(250)
        [(rise, high, busy_on_rise), (fall, low, busy_on_fall)] = board.edges[0]
        assert (high, low) == (1, 0) and 0 <= rise - target_edge <= 40
        assert fall - rise == 200 and board.edges[1] == []
        assert busy_on_rise == busy_on_fall == stalled
        if stalled:
            assert await board.command(0x10) == BUSY
        assert await board.command(0x24) == 4200
        assert await board.command(0x22) == 0x000300A1
        await board.cycles(20_000 if stalled else 10)
        assert (await board.command(0x16) >> 24 & 7) == (4 if stalled else 2)
        assert int(dut.uio_oe.value) == 0
        if not stalled:
            [transaction] = peer.frames
            assert transaction["bits"] == [1, 0, 1, 0, 0, 0, 0, 0] and transaction["ack"]
        observed.append(rise - target_edge)
    assert observed[0] == observed[1]
    dut._log.info("Camera start after external encoder edge, normal/stalled: %s clocks", observed)


@cocotb.test()
async def scheduled_output_survives_host_traffic_while_i2c_stalls(dut):
    """A submitted task must run while the host is repeatedly reading status."""

    peer = Peer()
    peer.hang_on_fall = True
    board = Board(dut, peer)
    await board.initialize()
    assert await board.command(0x17, 0, 0x81) == OK
    await board.load(firmware("i2c_probe.asm"))
    await board.submit(0, 0xA2, 4200, 4204, 200, 0)
    await board.step(4199)
    assert await board.command(0x14) == OK
    await board.cycles(7000)
    assert board.edges == [[], []]

    # Advance the encoder inside the selected SPI frame. The camera rising
    # edge must occur before that frame ends, with the protocol still stalled.
    await board.frame(packet(0x16), encoder_edge=True)
    frame_end = board.cycle
    for _ in range(8):
        status = await board.command(0x16)
        assert status != BAD_PACKET

    rises = [edge for edge in board.edges[0] if edge[1]]
    falls = [edge for edge in board.edges[0] if not edge[1]]
    assert len(rises) == 1 and len(falls) == 1
    assert 0 <= rises[0][0] - board.encoder_edge_at <= 40
    assert rises[0][0] < frame_end - 5 and rises[0][2]
    assert falls[0][0] - rises[0][0] == 200
    assert board.edges[1] == []
    await board.cycles(20_000)
    assert await board.command(0x16) >> 24 & 7 == 4
    assert int(dut.uio_oe.value) == 0


@cocotb.test()
async def task_slots_keep_results_and_independent_outputs_can_overlap(dut):
    board = Board(dut)
    await board.initialize()
    await board.submit(0, 100, 1, 1, 2400, 0)
    await board.submit(1, 101, 2, 2, 20, 0)
    await board.submit(2, 102, 2, 3, 80, 1)
    await board.submit(3, 103, 4, 4, 16, 1, ready=True)
    await board.submit(0, 104, 9, 9, 1, 1, result=SLOT_OCCUPIED)
    await board.step()
    await board.cycles(15)
    await board.step()
    await board.cycles(30)
    assert (board.previous & 3) == 3
    await board.step(3)
    await board.cycles(120)
    assert await board.command(0x22, 1) == 0x00060065
    assert await board.command(0x22, 2) == 0x00030066
    assert await board.command(0x22, 3) == 0x00040067
    await board.cycles(2400)
    assert await board.command(0x22, 0) == 0x00030064
    assert await board.command(0x21, 0) == SLOT_OCCUPIED
    assert await board.command(0x23, 0) == OK
    # A rejected submission preserves the staged descriptor for retry.
    assert await board.command(0x21, 0) == OK
    assert await board.command(0x22, 0) == 0x00010068
    assert await board.command(0x23, 0) == BAD_ARGUMENT
    assert [v[1] for v in board.edges[0]] == [1, 0]
    assert [v[1] for v in board.edges[1]] == [1, 0]


@cocotb.test()
async def position_capture_and_ready_condition_use_synchronized_inputs(dut):
    board = Board(dut)
    await board.initialize()
    await board.step(5)
    board.inputs |= 3  # Both rising edges are captured on the same clock.
    dut.ui_in.value = board.inputs
    await board.cycles(6)
    assert await board.command(0x30) == 6
    await board.set_pin(1, False)
    await board.set_pin(0, False)
    await board.step()
    await board.set_pin(0, True)
    assert await board.command(0x31) == 0x00030001  # overrun, pending, sequence 1
    assert await board.command(0x30) == 6
    assert await board.command(0x32) == OK
    assert await board.command(0x30) == BAD_ARGUMENT
    assert await board.command(0x33) == 7
    assert await board.command(0x21, 1) == INCOMPLETE
    await board.submit(1, 56, 8, 9, 12, 0, ready=True)
    await board.step()
    await board.cycles(20)
    assert board.edges[0] == []
    await board.set_pin(5, True)
    await board.cycles(35)
    assert await board.command(0x24, 1) == 8
    assert await board.command(0x22, 1) == 0x00030038
    assert board.edges[0][1][0] - board.edges[0][0][0] == 12


@cocotb.test()
async def program_store_accepts_the_full_image_and_runs_a_reloaded_uart(dut):
    board = Board(dut)
    await board.initialize()
    assert await board.command(0x14) == BAD_ARGUMENT
    bad = bytearray(packet(0x10))
    bad[-1] ^= 1
    await board.frame(bad)
    assert await board.frame(packet(0)) == BAD_PACKET
    assert await board.command(0x10) == OK
    assert await board.command(0x12, 0, 0xD0) == BAD_UPLOAD
    assert await board.command(0x13) == BAD_UPLOAD
    await board.load([0x20FF] + [0xE000] * 254 + [0xD000])
    assert await board.command(0x14) == OK
    status = await board.command(0x16)
    assert status >> 24 == 0x12 and (status >> 8 & 0x1FF) == 256

    await board.load(firmware("event_uart_tx.asm"))
    assert await board.command(0x14) == OK
    await board.cycles(1900)
    assert (await board.command(0x16) >> 24 & 7) == 2
    start = next(cycle for (cycle, value, enabled) in board.serial if not value and enabled
                 and any(old_cycle < cycle and old_value and old_enabled
                         for old_cycle, old_value, old_enabled in board.serial))
    bits = []
    for offset in range(10):
        at = start + 87 + offset * 174
        _, value, enabled = next(edge for edge in reversed(board.serial) if edge[0] <= at)
        assert enabled
        bits.append(value)
    assert bits == [0] + [(0xA5 >> bit) & 1 for bit in range(8)] + [1]


@cocotb.test()
async def reprogrammed_engine_exchanges_a_byte_with_an_spi_peer(dut):
    peer = SpiTarget(reply=0x69)
    board = Board(dut, spi_peer=peer)
    await board.initialize()
    await board.load(firmware("event_spi_mode0.asm"))
    assert await board.command(0x14) == OK
    await board.cycles(400)
    status = await board.command(0x16, 1)
    assert (status >> 24) & 7 == 2
    assert (status & 0xFF) == 0x69
    assert peer.completed
    assert peer.received == [(0xA6 >> bit) & 1 for bit in range(7, -1, -1)]
    assert int(dut.uio_oe.value) == 0

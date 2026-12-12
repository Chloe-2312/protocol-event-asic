"""Exercise the same Wishbone interface and checks as the cloud FPGA client."""

import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import event_mrg as fixture


class Wishbone:
    def __init__(self, dut):
        self.dut = dut

    async def initialize(self):
        self.dut.rst.value = 1
        self.dut.wb_cyc.value = 0
        self.dut.wb_stb.value = 0
        self.dut.wb_we.value = 0
        self.dut.wb_adr.value = 0
        self.dut.wb_dat_w.value = 0
        self.dut.wb_sel.value = 15
        cocotb.start_soon(Clock(self.dut.clk, 50, unit="ns").start())
        await ClockCycles(self.dut.clk, 4)
        await FallingEdge(self.dut.clk)
        self.dut.rst.value = 0

    async def transfer(self, offset, data=None):
        await FallingEdge(self.dut.clk)
        self.dut.wb_adr.value = offset // 4
        self.dut.wb_dat_w.value = data or 0
        self.dut.wb_we.value = data is not None
        self.dut.wb_cyc.value = 1
        self.dut.wb_stb.value = 1
        await RisingEdge(self.dut.clk)
        await ReadOnly()
        assert self.dut.wb_ack.value == 1
        result = int(self.dut.wb_dat_r.value)
        await FallingEdge(self.dut.clk)
        self.dut.wb_cyc.value = 0
        self.dut.wb_stb.value = 0
        return result

    async def command(self, word):
        await self.transfer(fixture.COMMAND, word)
        return await self.transfer(fixture.RESPONSE)


async def observe_waveforms(dut):
    """Independently count encoder edges and time the actual output transitions."""
    cycle = position = target_cycle = previous_step = previous_outputs = 0
    camera_edges = []
    reject_rises = 0
    while True:
        await FallingEdge(dut.clk)
        step = int(dut.encoder_step.value)
        await RisingEdge(dut.clk)
        await ReadOnly()
        cycle += 1
        if step and not previous_step:
            position += 1
            if position == fixture.TARGET:
                target_cycle = cycle
        previous_step = step
        outputs = int(dut.pulses.value)
        if (outputs ^ previous_outputs) & 1:
            camera_edges.append((outputs & 1, position, cycle))
        if outputs & 2 and not previous_outputs & 2:
            reject_rises += 1
        previous_outputs = outputs
        if dut.done.value:
            break
    [(high, launch_position, rise), (low, _, fall)] = camera_edges
    assert (high, low, reject_rises) == (1, 0, 0)
    return launch_position, rise - target_cycle, fall - rise


async def run_case(bus, stalled, variable_speed):
    await bus.transfer(fixture.CONTROL, fixture.RESET)
    for word in fixture.setup_commands():
        assert await bus.command(word) == fixture.OK, f"Command: {word:#08x}"

    control = fixture.START | (fixture.STALL if stalled else 0)
    if variable_speed:
        control |= fixture.VARIABLE_SPEED
    if stalled:
        # Replay the host starting the two runs at different scan phases.
        await ClockCycles(bus.dut.clk, 3)
    waveform = cocotb.start_soon(observe_waveforms(bus.dut))
    await bus.transfer(fixture.CONTROL, control)
    for _ in range(15):
        await ClockCycles(bus.dut.clk, 10_000)
        status = await bus.transfer(fixture.STATUS)
        if status & fixture.DONE:
            break
    else:
        raise AssertionError(f"FPGA fixture did not finish: {status:#x}")

    registers = [await bus.transfer(offset) for offset in
                 (fixture.CAMERA_COUNT, fixture.CAMERA_POSITION, fixture.CAMERA_DELAY,
                  fixture.CAMERA_WIDTH, fixture.REJECT_COUNT)]
    task = await bus.command(fixture.command_word(0x22))
    protocol = await bus.command(fixture.command_word(0x16))
    observations = fixture.validate(status, registers, task, protocol, stalled=stalled)
    assert await bus.command(fixture.command_word(0x24)) == observations[0]
    assert observations == await waveform
    return observations


@cocotb.test()
async def same_trigger_at_constant_and_variable_speeds(dut):
    bus = Wishbone(dut)
    await bus.initialize()
    for variable_speed in (False, True):
        normal = await run_case(bus, stalled=False, variable_speed=variable_speed)
        stalled = await run_case(bus, stalled=True, variable_speed=variable_speed)
        assert normal == stalled, (normal, stalled)
        dut._log.info("%s speed: position %d, delay %d, pulse width %d for both I2C cases",
                      "Variable" if variable_speed else "Constant", *normal)

#!/usr/bin/env python3
"""Run the event-control acceptance workload on a Manhattan Reasoning FPGA."""

from pathlib import Path
from time import monotonic, sleep

from event_host import program_packets, task_packets
from forg_firmware import assemble

ROOT = Path(__file__).resolve().parents[1]

# Byte offsets. The FPGA top receives Wishbone word addresses.
COMMAND, RESPONSE, CONTROL, STATUS = 0x00, 0x04, 0x08, 0x0C
CAMERA_COUNT, CAMERA_POSITION, CAMERA_DELAY = 0x10, 0x14, 0x18
CAMERA_WIDTH, REJECT_COUNT = 0x1C, 0x20
START, STALL, VARIABLE_SPEED, RESET = 1, 2, 4, 8
DONE = 2
OK = 0xA5000000
TARGET, LATEST, WIDTH, MAX_DELAY = 4200, 4204, 200, 40
TASK_ID = 0xA1


def command_word(opcode, address=0, data=0):
    return opcode << 16 | address << 8 | data


def setup_commands():
    yield command_word(0x17, data=0x81)  # SCL and SDA are open drain.
    source = ROOT / "firmware" / "i2c_probe.asm"
    words = assemble(source.read_text(), depth=256, pad=False)
    frames = program_packets(words) + task_packets(0, TASK_ID, TARGET, LATEST, WIDTH, 0)
    for frame in frames:
        yield command_word(*frame[:3])  # Wishbone already supplies the command bytes.


def validate(status, registers, task, protocol, *, stalled):
    launches, position, delay, width, reject_launches = registers
    assert launches == 1 and reject_launches == 0, registers
    assert TARGET <= position <= LATEST and delay <= MAX_DELAY, registers
    assert width == WIDTH, registers
    assert status & (1 | 4 | 16) == 0, f"Not idle with released pins: {status:#x}"
    assert status & DONE, status
    assert bool(status & 8) == stalled, f"Unexpected I²C busy state at trigger: {status:#x}"
    assert bool(status & 32) != stalled, f"Unexpected I²C ACK: {status:#x}"
    assert bool(status & 64) == stalled, f"Unexpected SCL hold: {status:#x}"
    assert task == 0x00030000 | TASK_ID, f"Unexpected task status: {task:#x}"
    assert (protocol >> 24) & 7 == (4 if stalled else 2), f"I²C status: {protocol:#x}"
    return position, delay, width


def run_case(app, *, stalled, variable_speed):
    def command(word):
        app.write(COMMAND, word)
        return app.read(RESPONSE)

    app.write(CONTROL, RESET)
    for word in setup_commands():
        result = command(word)
        if result != OK:
            raise RuntimeError(f"Command {word:#08x} returned {result:#010x}")

    flags = START | (STALL if stalled else 0) | (VARIABLE_SPEED if variable_speed else 0)
    app.write(CONTROL, flags)
    deadline = monotonic() + 5
    while not (status := app.read(STATUS)) & DONE:
        if monotonic() >= deadline:
            raise TimeoutError(f"FPGA fixture did not finish: status = {status:#x}")
        sleep(0.01)

    registers = [app.read(offset) for offset in
                 (CAMERA_COUNT, CAMERA_POSITION, CAMERA_DELAY, CAMERA_WIDTH, REJECT_COUNT)]
    observations = validate(status, registers, command(command_word(0x22)),
                            command(command_word(0x16)), stalled=stalled)
    assert command(command_word(0x24)) == observations[0], "Trigger position disagrees with task record"
    return observations


def main():
    import manhattan_reasoning_gym as mrg

    app = mrg.cloud.App(
        "forg_event_control",
        design=str(ROOT / "src" / "event_mrg.v"),
        sources=["event_control_system.v", "event_scheduler.v", "event_protocol_engine.v"],
        sys_clk_freq=20_000_000,
        timing_target_mhz=20,
        local=False,
    )
    with app:
        for variable_speed in (False, True):
            normal = run_case(app, stalled=False, variable_speed=variable_speed)
            stalled = run_case(app, stalled=True, variable_speed=variable_speed)
            speed = "variable" if variable_speed else "constant"
            for mode, (position, delay, width) in (("normal", normal), ("stalled", stalled)):
                print(f"{speed} speed, I2C {mode}: position {position}, "
                      f"delay {delay} clocks, width {width} clocks")
            assert normal == stalled, (normal, stalled)
        if app.design_clock_hz is not None:
            print(f"FPGA design clock: {app.design_clock_hz:g} Hz")


if __name__ == "__main__":
    main()

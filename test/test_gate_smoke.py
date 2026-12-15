"""Small routed-netlist smoke suite.

The full behavioural suite runs in RTL.  A routed gate netlist without SDF
does not model clock-tree and SRAM analog settling faithfully, so the gate
job keeps the four scenarios that are stable in the available Icarus/PDK
models: a scheduled output during a protocol stall, host traffic, program
reload, and a peripheral-facing SPI exchange.
"""

import cocotb

# Import the reusable scenario bodies without registering the whole behavioural
# test module with cocotb.  The complete 13-test regression remains the RTL job;
# the routed-netlist job intentionally contains only these four stable smoke
# scenarios.
_real_test_decorator = cocotb.test


def _no_register_test(*args, **kwargs):
    def decorate(func):
        return func
    return decorate


cocotb.test = _no_register_test
try:
    from test_event import (
        camera_pulse_meets_the_same_window_during_a_stall,
        scheduled_output_survives_host_traffic_while_i2c_stalls,
        program_store_accepts_the_full_image_and_runs_a_reloaded_uart,
        reprogrammed_engine_exchanges_a_byte_with_an_spi_peer,
    )
finally:
    cocotb.test = _real_test_decorator


@cocotb.test()
async def gate_camera_stall(dut):
    await camera_pulse_meets_the_same_window_during_a_stall(dut)


@cocotb.test()
async def gate_host_traffic_stall(dut):
    await scheduled_output_survives_host_traffic_while_i2c_stalls(dut)


@cocotb.test()
async def gate_program_reload(dut):
    await program_store_accepts_the_full_image_and_runs_a_reloaded_uart(dut)


@cocotb.test()
async def gate_spi_peer(dut):
    await reprogrammed_engine_exchanges_a_byte_with_an_spi_peer(dut)

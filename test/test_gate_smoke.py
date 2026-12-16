"""Small routed-netlist smoke suite.

The hosted job checks stalls, host traffic, overlapping outputs after reset,
program reload, and SPI exchange. Static timing analysis covers physical
delays separately from this functional simulation.
"""

import cocotb

# Import the reusable scenario bodies without registering the whole behavioural
# test module with cocotb.  The complete 13-test regression remains the RTL job;
# the hosted routed-netlist job runs the scenarios below.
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
        task_slots_keep_results_and_independent_outputs_can_overlap,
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
async def gate_four_slots_and_both_outputs(dut):
    await task_slots_keep_results_and_independent_outputs_can_overlap(dut)


@cocotb.test()
async def gate_program_reload(dut):
    await program_store_accepts_the_full_image_and_runs_a_reloaded_uart(dut)


@cocotb.test()
async def gate_spi_peer(dut):
    await reprogrammed_engine_exchanges_a_byte_with_an_spi_peer(dut)

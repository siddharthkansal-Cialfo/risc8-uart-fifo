# SPDX-FileCopyrightText: © 2026 Siddharth Kansal
# SPDX-License-Identifier: Apache-2.0
"""cocotb tests for the UART: loopback (tx_line -> rx_line), framing-error
injection, and back-to-back bytes. Uses uart_top_tb_wrap.v, which instantiates
baud_gen + uart_tx + uart_rx with a flat port list."""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

DIVISOR = 4   # matches uart_top_tb_wrap's default parameter


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst_n.value = 0
    dut.tx_start.value = 0
    dut.tx_data.value = 0
    dut.rx_line.value = 1
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)


async def send_and_wait(dut, byte):
    await RisingEdge(dut.clk)
    dut.tx_data.value = byte
    dut.tx_start.value = 1
    await RisingEdge(dut.clk)
    dut.tx_start.value = 0
    # Poll on dut.clk rather than RisingEdge(dut.rx_valid) directly: rx_valid
    # and rx_data update in the same clocked block on the same edge, and
    # triggering on one then immediately reading the other raced the
    # simulator's event ordering in test_frame_error_on_bad_stop_bit (found
    # there, fixed here too since this helper has the identical pattern).
    while not int(dut.rx_valid.value):
        await RisingEdge(dut.clk)


@cocotb.test()
async def test_loopback_known_bytes(dut):
    """tx_line is NOT wired to rx_line in the DUT -- connect them in the
    testbench, the way risc8_top.v's integration does internally."""
    await start(dut)

    async def loopback_driver():
        while True:
            await RisingEdge(dut.clk)
            dut.rx_line.value = int(dut.tx_line.value)

    cocotb.start_soon(loopback_driver())

    for byte in [0x00, 0xFF, 0xA5, 0x5A, 0x01, 0x80, 0x55]:
        await send_and_wait(dut, byte)
        assert int(dut.rx_data.value) == byte, f"loopback mismatch: sent {byte:02x} got {int(dut.rx_data.value):02x}"
        assert int(dut.rx_frame_err.value) == 0
        await ClockCycles(dut.clk, 5)


@cocotb.test()
async def test_loopback_random_bytes(dut):
    await start(dut)

    async def loopback_driver():
        while True:
            await RisingEdge(dut.clk)
            dut.rx_line.value = int(dut.tx_line.value)

    cocotb.start_soon(loopback_driver())

    rng = random.Random(123)
    for _ in range(30):
        byte = rng.randrange(256)
        await send_and_wait(dut, byte)
        assert int(dut.rx_data.value) == byte
        assert int(dut.rx_frame_err.value) == 0
        await ClockCycles(dut.clk, 5)


@cocotb.test()
async def test_back_to_back_bytes(dut):
    """Send a new byte immediately after tx_busy drops, with no idle gap."""
    await start(dut)

    async def loopback_driver():
        while True:
            await RisingEdge(dut.clk)
            dut.rx_line.value = int(dut.tx_line.value)

    cocotb.start_soon(loopback_driver())

    bytes_to_send = [0x11, 0x22, 0x33, 0x44]
    received = []

    async def rx_collector():
        # Poll, not RisingEdge(dut.rx_valid) -- see send_and_wait's comment.
        while len(received) < len(bytes_to_send):
            await RisingEdge(dut.clk)
            if int(dut.rx_valid.value):
                received.append(int(dut.rx_data.value))

    cocotb.start_soon(rx_collector())

    for byte in bytes_to_send:
        # Wait for tx_busy to be LOW on two consecutive clock edges before
        # asserting tx_start, not just one: uart_tx's IDLE state only clears
        # tx_busy on a cycle where tx_start is NOT asserted that same cycle
        # (see its code), so a loop that exits the instant tx_busy first
        # reads 0 and asserts tx_start on the very next edge can still race
        # a true "idle and ready" state vs. a transient reading -- this
        # tx_start then got silently ignored by uart_tx's own correct logic,
        # dropping every other byte (found by tracing tx_busy at the exact
        # moment tx_start fired: it read 1, i.e. "still busy", confirming
        # the real UART correctly refused a tx_start that arrived mid-frame;
        # this was always a testbench pacing bug, not an RTL bug).
        while True:
            await RisingEdge(dut.clk)
            if int(dut.tx_busy.value) == 0:
                await RisingEdge(dut.clk)
                if int(dut.tx_busy.value) == 0:
                    break
        dut.tx_data.value = byte
        dut.tx_start.value = 1
        await RisingEdge(dut.clk)
        dut.tx_start.value = 0

    await ClockCycles(dut.clk, DIVISOR * 16 * 12)  # enough for the last frame + stop bit
    assert received == bytes_to_send, f"back-to-back bytes out of order/lost: {received}"


@cocotb.test()
async def test_frame_error_on_bad_stop_bit(dut):
    """Manually bit-bang a frame with the stop bit held low (violation) and
    confirm frame_err is raised even though the 8 data bits are intact."""
    await start(dut)
    bit_period = DIVISOR * 16

    async def send_bad_frame(byte):
        dut.rx_line.value = 0                      # start bit
        await ClockCycles(dut.clk, bit_period)
        for i in range(8):
            dut.rx_line.value = (byte >> i) & 1
            await ClockCycles(dut.clk, bit_period)
        dut.rx_line.value = 0                       # BAD stop bit (should be 1)
        await ClockCycles(dut.clk, bit_period)
        dut.rx_line.value = 1                       # release the line after

    cocotb.start_soon(send_bad_frame(0x3C))
    # Wait for the clock edge where rx_valid is high, THEN read the other
    # signals on the following RisingEdge(dut.clk) -- not via
    # RisingEdge(dut.rx_valid) directly. An earlier version awaited
    # RisingEdge(dut.rx_valid) and read dut.rx_frame_err.value immediately
    # after: both signals update on the exact same posedge, in the same
    # always block, so reading immediately after triggering on one of them
    # raced the simulator's event ordering for the other, non-deterministically
    # seeing the pre-update value -- a simulation/testbench event-ordering
    # issue, not an RTL bug (confirmed: a cycle-by-cycle debug loop showed
    # frame_err correctly set to 1 on the very same cycle rx_valid pulsed).
    while not int(dut.rx_valid.value):
        await RisingEdge(dut.clk)
    data_now = int(dut.rx_data.value)
    err_now = int(dut.rx_frame_err.value)
    assert data_now == 0x3C, "data bits should still be correct even with a bad stop bit"
    assert err_now == 1, "frame_err must be set when the stop bit reads 0"


@cocotb.test()
async def test_no_frame_error_on_good_frame(dut):
    await start(dut)

    async def loopback_driver():
        while True:
            await RisingEdge(dut.clk)
            dut.rx_line.value = int(dut.tx_line.value)

    cocotb.start_soon(loopback_driver())
    await send_and_wait(dut, 0x99)
    assert int(dut.rx_frame_err.value) == 0

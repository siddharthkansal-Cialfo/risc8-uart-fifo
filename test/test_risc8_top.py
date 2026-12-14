# SPDX-FileCopyrightText: © 2026 Siddharth Kansal
# SPDX-License-Identifier: Apache-2.0
"""cocotb integration test: the full SoC (CPU + data RAM + 2 FIFOs + UART)
running the real UART-echo program (test/programs/uart_echo.asm, assembled
by scripts/asm.py), with bytes driven in and checked out over the actual
serial pins -- no hierarchical pokes into the CPU's internals.
"""
import os
import random
import subprocess
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

DIVISOR = 4   # must match risc8_top's BAUD_DIVISOR parameter below
BIT_PERIOD_CYCLES = DIVISOR * 16

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
PROGRAMS_DIR = os.path.join(THIS_DIR, "programs")
REPO_ROOT = os.path.dirname(THIS_DIR)


def assemble_program(asm_name, hex_name):
    """Run the real assembler (scripts/asm.py), not a hand-encoded program,
    so the integration test also exercises the toolchain end to end."""
    asm_path = os.path.join(PROGRAMS_DIR, asm_name)
    hex_path = os.path.join(PROGRAMS_DIR, hex_name)
    subprocess.run(
        [sys.executable, os.path.join(REPO_ROOT, "scripts", "asm.py"), asm_path, "-o", hex_path],
        check=True,
    )
    return hex_path


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.uart_rx_in.value = 1
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)


async def send_byte(dut, byte):
    """Bit-bang one 8N1 frame onto uart_rx_in."""
    dut.uart_rx_in.value = 0                                  # start bit
    await ClockCycles(dut.clk, BIT_PERIOD_CYCLES)
    for i in range(8):
        dut.uart_rx_in.value = (byte >> i) & 1
        await ClockCycles(dut.clk, BIT_PERIOD_CYCLES)
    dut.uart_rx_in.value = 1                                  # stop bit
    await ClockCycles(dut.clk, BIT_PERIOD_CYCLES)


async def recv_byte(dut, timeout_cycles=20000):
    """Wait for a start bit on uart_tx_out, then sample each bit at its
    mid-point (mirrors how uart_rx.v itself samples, for an independent
    check from the testbench side)."""
    waited = 0
    while int(dut.uart_tx_out.value) == 1:
        await RisingEdge(dut.clk)
        waited += 1
        if waited > timeout_cycles:
            raise TimeoutError("no start bit seen on uart_tx_out")
    await ClockCycles(dut.clk, BIT_PERIOD_CYCLES // 2)  # mid of start bit
    data = 0
    for i in range(8):
        await ClockCycles(dut.clk, BIT_PERIOD_CYCLES)
        data |= (int(dut.uart_tx_out.value) << i)
    await ClockCycles(dut.clk, BIT_PERIOD_CYCLES)
    stop_ok = int(dut.uart_tx_out.value) == 1
    return data, stop_ok


@cocotb.test()
async def test_uart_echo_single_bytes(dut):
    assemble_program("uart_echo.asm", "uart_echo.hex")
    await start(dut)
    for byte in [0x41, 0x00, 0xFF, 0xA5]:
        await send_byte(dut, byte)
        data, stop_ok = await recv_byte(dut)
        assert data == byte, f"echo mismatch: sent {byte:02x} got {data:02x}"
        assert stop_ok, f"bad stop bit on echo of {byte:02x}"
        assert int(dut.dbg_rx_frame_err.value) == 0
        await ClockCycles(dut.clk, 20)


@cocotb.test()
async def test_uart_echo_random_bytes(dut):
    assemble_program("uart_echo.asm", "uart_echo.hex")
    await start(dut)
    rng = random.Random(55)
    for _ in range(15):
        byte = rng.randrange(256)
        await send_byte(dut, byte)
        data, stop_ok = await recv_byte(dut)
        assert data == byte, f"echo mismatch: sent {byte:02x} got {data:02x}"
        assert stop_ok
        await ClockCycles(dut.clk, 20)


@cocotb.test()
async def test_no_overrun_under_normal_pacing(dut):
    """The echo program polls fast enough that, sent one at a time with the
    CPU allowed to finish each echo, the RX FIFO should never overrun."""
    assemble_program("uart_echo.asm", "uart_echo.hex")
    await start(dut)
    for byte in [0x10, 0x20, 0x30]:
        await send_byte(dut, byte)
        await recv_byte(dut)
        assert int(dut.dbg_rx_fifo_overrun.value) == 0, "unexpected RX FIFO overrun under normal pacing"
        await ClockCycles(dut.clk, 20)

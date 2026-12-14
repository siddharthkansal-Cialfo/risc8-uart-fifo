# SPDX-FileCopyrightText: © 2026 Siddharth Kansal
# SPDX-License-Identifier: Apache-2.0
"""cocotb tests for regfile8.v: write/read, reset, independent dual read ports."""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst_n.value = 0
    dut.rd_sel.value = 0
    dut.rs2_sel.value = 0
    dut.we.value = 0
    dut.wr_data.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 1)


async def write_reg(dut, idx, val):
    await FallingEdge(dut.clk)
    dut.rd_sel.value = idx
    dut.we.value = 1
    dut.wr_data.value = val
    await FallingEdge(dut.clk)
    dut.we.value = 0


@cocotb.test()
async def test_reset_clears_all(dut):
    await start(dut)
    for i in range(8):
        dut.rd_sel.value = i
        await cocotb.triggers.Timer(1, unit="ns")
        assert int(dut.rd_data.value) == 0, f"R{i} not zero after reset"


@cocotb.test()
async def test_write_then_read(dut):
    await start(dut)
    for i in range(8):
        await write_reg(dut, i, (i * 17 + 3) & 0xFF)
    await cocotb.triggers.Timer(1, unit="ns")
    for i in range(8):
        dut.rd_sel.value = i
        await cocotb.triggers.Timer(1, unit="ns")
        assert int(dut.rd_data.value) == ((i * 17 + 3) & 0xFF)


@cocotb.test()
async def test_dual_read_ports_independent(dut):
    await start(dut)
    for i in range(8):
        await write_reg(dut, i, i * 2)
    dut.rd_sel.value = 3
    dut.rs2_sel.value = 6
    await cocotb.triggers.Timer(1, unit="ns")
    assert int(dut.rd_data.value) == 6
    assert int(dut.rs2_data.value) == 12


@cocotb.test()
async def test_random_writes(dut):
    await start(dut)
    rng = random.Random(7)
    shadow = [0] * 8
    for _ in range(200):
        idx = rng.randrange(8)
        val = rng.randrange(256)
        await write_reg(dut, idx, val)
        shadow[idx] = val
        dut.rd_sel.value = idx
        await cocotb.triggers.Timer(1, unit="ns")
        assert int(dut.rd_data.value) == val
    for i in range(8):
        dut.rd_sel.value = i
        await cocotb.triggers.Timer(1, unit="ns")
        assert int(dut.rd_data.value) == shadow[i], f"R{i} shadow mismatch"

# SPDX-FileCopyrightText: © 2026 Siddharth Kansal
# SPDX-License-Identifier: Apache-2.0
"""cocotb tests for alu8.v: ADD/SUB/AND, flags, exhaustive + random."""
import random

import cocotb
from cocotb.triggers import Timer

import risc8_model as model

OP_ADD, OP_SUB, OP_AND = 0, 1, 2


async def check(dut, op, a, b):
    dut.op.value = op
    dut.a.value = a
    dut.b.value = b
    await Timer(1, unit="ns")
    exp_r, exp_z, exp_c = model.alu(op, a, b)
    assert int(dut.result.value) == exp_r, f"op={op} a={a} b={b}: result {int(dut.result.value)} != {exp_r}"
    assert int(dut.zero.value) == exp_z, f"op={op} a={a} b={b}: zero {int(dut.zero.value)} != {exp_z}"
    assert int(dut.carry.value) == exp_c, f"op={op} a={a} b={b}: carry {int(dut.carry.value)} != {exp_c}"


@cocotb.test()
async def test_add_known_values(dut):
    for a, b in [(0, 0), (1, 1), (0xFF, 1), (0x80, 0x80), (10, 20), (255, 255)]:
        await check(dut, OP_ADD, a, b)


@cocotb.test()
async def test_sub_known_values(dut):
    for a, b in [(0, 0), (5, 3), (3, 5), (0, 1), (0xFF, 0xFF), (0x80, 0x7F)]:
        await check(dut, OP_SUB, a, b)


@cocotb.test()
async def test_and_known_values(dut):
    for a, b in [(0xFF, 0x0F), (0xAA, 0x55), (0, 0xFF), (0xFF, 0xFF)]:
        await check(dut, OP_AND, a, b)


@cocotb.test()
async def test_zero_flag_exhaustive_for_sub(dut):
    """Z must be set exactly when result == 0, for every a (SUB a,a == 0)."""
    for a in range(256):
        await check(dut, OP_SUB, a, a)


@cocotb.test()
async def test_random_all_ops(dut):
    rng = random.Random(42)
    for _ in range(500):
        op = rng.choice([OP_ADD, OP_SUB, OP_AND])
        a, b = rng.randrange(256), rng.randrange(256)
        await check(dut, op, a, b)

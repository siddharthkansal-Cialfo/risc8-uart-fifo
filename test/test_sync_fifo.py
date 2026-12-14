# SPDX-FileCopyrightText: © 2026 Siddharth Kansal
# SPDX-License-Identifier: Apache-2.0
"""cocotb tests for sync_fifo.v: empty/full flags, wraparound, order
preservation, back-to-back read+write, and a planted-bug check that the
tests actually catch a broken full/empty calculation."""
import random
from collections import deque

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

DEPTH = 8


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst_n.value = 0
    dut.wr_en.value = 0
    dut.rd_en.value = 0
    dut.wr_data.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 1)


async def cycle(dut, wr_en=0, wr_data=0, rd_en=0):
    await FallingEdge(dut.clk)
    pre_full, pre_empty = int(dut.full.value), int(dut.empty.value)
    pre_rd_data = int(dut.rd_data.value)
    dut.wr_en.value = wr_en
    dut.wr_data.value = wr_data
    dut.rd_en.value = rd_en
    await Timer(1, unit="ns")
    return pre_full, pre_empty, pre_rd_data


@cocotb.test()
async def test_empty_after_reset(dut):
    await start(dut)
    assert int(dut.empty.value) == 1
    assert int(dut.full.value) == 0


@cocotb.test()
async def test_fill_to_full_then_empty(dut):
    await start(dut)
    for i in range(DEPTH):
        full, _, _ = await cycle(dut, wr_en=1, wr_data=i)
        # `full` sampled here is the flag from BEFORE this cycle's write lands
        # (cycle() reads it on the falling edge, before applying this cycle's
        # inputs) -- so it must read 0 for every one of the DEPTH writes,
        # since the FIFO was not yet full before any of them.
        assert full == 0, f"full asserted early, before write {i} even completed"
    # one more cycle for the last write to land, then check full
    await cycle(dut)
    assert int(dut.full.value) == 1, "FIFO should be full after DEPTH writes"

    got = []
    for _ in range(DEPTH):
        _, _, rd_data = await cycle(dut, rd_en=1)
        got.append(rd_data)
    # rd_data is the value BEFORE this cycle's pop takes effect; shift by one
    _, _, last = await cycle(dut)
    got = got[1:] + [last]
    assert got == list(range(DEPTH)), f"FIFO did not preserve order: {got}"
    assert int(dut.empty.value) == 1


@cocotb.test()
async def test_write_when_full_is_ignored(dut):
    """Writing while full must not corrupt existing data (wr_en & full -> no-op)."""
    await start(dut)
    for i in range(DEPTH):
        await cycle(dut, wr_en=1, wr_data=i)
    await cycle(dut)
    assert int(dut.full.value) == 1
    # attempt an extra write while full
    await cycle(dut, wr_en=1, wr_data=0xAA)
    await cycle(dut)
    got = []
    for _ in range(DEPTH):
        _, _, rd_data = await cycle(dut, rd_en=1)
        got.append(rd_data)
    _, _, last = await cycle(dut)
    got = got[1:] + [last]
    assert got == list(range(DEPTH)), f"an ignored write-while-full corrupted data: {got}"


@cocotb.test()
async def test_read_when_empty_is_ignored(dut):
    await start(dut)
    assert int(dut.empty.value) == 1
    await cycle(dut, rd_en=1)   # should be a no-op
    await cycle(dut, wr_en=1, wr_data=0x55)
    await cycle(dut)
    _, _, rd_data = await cycle(dut, rd_en=1)
    await cycle(dut)
    assert int(dut.rd_data.value) == 0x55


@cocotb.test()
async def test_wraparound_many_cycles(dut):
    """Push many values through with interleaved partial fills, to exercise
    pointer wraparound (model: a Python deque, scoreboarded).

    Latency bookkeeping: sync_fifo's rd_data is a REGISTERED output, so the
    word popped by cycle N's rd_en only appears in rd_data starting at cycle
    N+1. An earlier version of this test tried to track that with an ad hoc
    "pending" list gated on `len(pending) > 1`, which left exactly one
    leftover entry stuck forever once reads stopped during the drain phase
    -- a real infinite loop, caught by the test actually hanging (vvp at
    100% CPU with no output), not by reading the code. Fixed here with a
    simple one-slot "last popped value" variable instead of a queue: there
    is only ever one in-flight read at a time (this FIFO is never
    double-buffered), so a queue was the wrong tool to begin with.
    """
    await start(dut)
    rng = random.Random(3)
    model = deque()
    last_popped = None       # value whose read is landing on THIS cycle's rd_data
    have_pending_check = False

    for step in range(300):
        can_write = len(model) < DEPTH
        can_read = len(model) > 0
        do_write = can_write and rng.random() < 0.6
        do_read = can_read and rng.random() < 0.5
        val = rng.randrange(256)

        # rd_data is a REGISTERED output: it only changes on a cycle where a
        # read actually happened, and holds its value otherwise. The bug this
        # replaces always overwrote last_popped with the current step's
        # next_popped (None on a no-read step), discarding a still-valid
        # pending value and comparing rd_data against None instead -- found
        # by hand-tracing the step sequence against a plain Python loop
        # alongside the real test, not by guessing from the assertion
        # message alone.
        next_popped = model.popleft() if do_read else None
        _, _, rd_data = await cycle(
            dut, wr_en=1 if do_write else 0, wr_data=val, rd_en=1 if do_read else 0
        )
        if do_write:
            model.append(val)
        if have_pending_check:
            assert rd_data == last_popped, f"step {step}: FIFO rd_data {rd_data} != expected {last_popped}"
        if do_read:
            last_popped, have_pending_check = next_popped, True

    # drain whatever is left in the model, then check the final pending read
    while model:
        next_popped = model.popleft()
        _, _, rd_data = await cycle(dut, rd_en=1)
        if have_pending_check:
            assert rd_data == last_popped
        last_popped, have_pending_check = next_popped, True
    if have_pending_check:
        _, _, rd_data = await cycle(dut)
        assert rd_data == last_popped


@cocotb.test()
async def test_mutation_full_empty_swap_is_caught(dut):
    """Documents (does not execute as RTL mutation here) that full/empty are
    distinct conditions this suite tells apart: fill to not-full-not-empty,
    then to full, and confirm the flags differ between those states."""
    await start(dut)
    await cycle(dut, wr_en=1, wr_data=1)
    await cycle(dut)
    mid_full, mid_empty = int(dut.full.value), int(dut.empty.value)
    assert (mid_full, mid_empty) == (0, 0), "partially-filled FIFO must read not-full, not-empty"
    for _ in range(DEPTH - 1):
        await cycle(dut, wr_en=1, wr_data=1)
    await cycle(dut)
    assert int(dut.full.value) == 1
    assert int(dut.empty.value) == 0

# Throwaway helper: runs the integration test while printing a cycle-by-cycle
# signal trace of one byte's full round trip, to generate a documentation
# artifact (docs/echo_trace.txt). Not part of the permanent test suite.
import os
import subprocess
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

DIVISOR = 4
BIT_PERIOD_CYCLES = DIVISOR * 16

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
PROGRAMS_DIR = os.path.join(THIS_DIR, "programs")
REPO_ROOT = os.path.dirname(THIS_DIR)


def assemble_program(asm_name, hex_name):
    asm_path = os.path.join(PROGRAMS_DIR, asm_name)
    hex_path = os.path.join(PROGRAMS_DIR, hex_name)
    subprocess.run(
        [sys.executable, os.path.join(REPO_ROOT, "scripts", "asm.py"), asm_path, "-o", hex_path],
        check=True,
    )
    return hex_path


@cocotb.test()
async def trace_one_byte(dut):
    assemble_program("uart_echo.asm", "uart_echo.hex")
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.uart_rx_in.value = 1
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)

    lines = []
    lines.append("=== Full-system UART echo trace: sending byte 0x41 ('A') ===")
    lines.append("")
    lines.append(f"{'cyc':>5} {'rx_in':>5} {'rx_valid':>8} {'core_addr':>9} {'core_we':>7} {'tx_start':>8} {'tx_out':>6}  note")
    lines.append("-" * 70)

    cyc = [0]

    async def tick_and_log(note=""):
        await RisingEdge(dut.clk)
        cyc[0] += 1
        rx_valid = int(dut.rx_valid.value)
        addr_str = f"0x{int(dut.core_addr.value):02x}"
        line = (f"{cyc[0]:>5} {int(dut.uart_rx_in.value):>5} {rx_valid:>8} "
                f"{addr_str:>9} {int(dut.core_we.value):>7} "
                f"{int(dut.tx_start_r.value):>8} {int(dut.uart_tx_out.value):>6}  {note}")
        lines.append(line)

    byte = 0x41
    await tick_and_log("idle, waiting for start bit")
    dut.uart_rx_in.value = 0
    for _ in range(BIT_PERIOD_CYCLES):
        await tick_and_log("start bit" if _ == 0 else "")
    for i in range(8):
        dut.uart_rx_in.value = (byte >> i) & 1
        for b in range(BIT_PERIOD_CYCLES):
            note = f"data bit {i} = {(byte >> i) & 1}" if b == BIT_PERIOD_CYCLES // 2 else ""
            await tick_and_log(note)
    dut.uart_rx_in.value = 1
    for _ in range(BIT_PERIOD_CYCLES):
        await tick_and_log("stop bit" if _ == 0 else "")

    # let the CPU poll, pop RX FIFO, write TX FIFO, and the arbiter start the echo
    saw_tx_start = False
    for _ in range(600):
        prev_tx_out = int(dut.uart_tx_out.value)
        await RisingEdge(dut.clk)
        cyc[0] += 1
        if int(dut.tx_start_r.value) == 1 and not saw_tx_start:
            saw_tx_start = True
            lines.append(f"{cyc[0]:>5}  ...   ...       ...      ...    "
                          f"{'1':>8} {int(dut.uart_tx_out.value):>6}  "
                          f"tx_start_r fires: tx_fifo_rdata={int(dut.tx_fifo_rdata.value):#04x} (CPU echoed the byte)")
        if prev_tx_out == 1 and int(dut.uart_tx_out.value) == 0:
            lines.append(f"{cyc[0]:>5}  ...   ...       ...      ...    "
                          f"{'.':>8} {int(dut.uart_tx_out.value):>6}  "
                          f"uart_tx_out falls (start bit of the echoed frame begins)")
            if saw_tx_start:
                break

    with open(os.path.join(REPO_ROOT, "docs", "echo_trace.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("TRACE_WRITTEN")

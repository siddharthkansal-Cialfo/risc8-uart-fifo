# 8-bit RISC Controller + UART + FIFO (Verilog)

A small, hand-built SoC: an 8-bit multi-cycle RISC CPU, a UART transceiver
(16x-oversampled receiver, 8N1), and synchronous FIFOs, integrated so the CPU
echoes bytes over a real serial interface by polling memory-mapped registers.
Verified with cocotb across 5 test suites (23 tests total), all passing
against the actual RTL, not a simplified stand-in.

## Why these three blocks together

A CPU that can only compute is not yet a controller; a UART that nothing
drives is not yet a peripheral. Putting them together, with FIFOs as the
real buffering layer between a slow serial line and a CPU that runs far
faster, is the smallest system that still has genuine integration problems:
clock-domain-style timing between registered and combinational interfaces,
memory-mapped I/O address decoding, and a toolchain (assembler) to generate
real programs for it.

## Architecture

```
          ┌─────────────┐      ┌──────────────┐
  PC ───► │  prog_mem   │      │   data_mem   │◄─── core_addr (0x00-0xFD)
          │ (256 x16b)  │      │ (256 x 8b)   │
          └──────┬──────┘      └──────┬───────┘
                 │ instr               │ rdata
          ┌──────▼─────────────────────▼───────┐
          │           risc8_core                │
          │  regfile8 ─ alu8 ─ control FSM       │
          └──────┬───────────────────────────────┘
                 │ dmem_addr / dmem_we / dmem_wdata / dmem_re_early
          ┌──────▼───────────────────────────────┐
          │   risc8_top: address decode            │
          │   0xFE -> UART_DATA, 0xFF -> UART_STATUS│
          └───┬─────────────────────────────┬──────┘
     ┌─────────▼─────────┐         ┌─────────▼─────────┐
     │  TX: sync_fifo      │         │  RX: uart_rx        │
     │  -> uart_tx -> pin   │         │  pin -> sync_fifo    │
     └─────────────────────┘         └─────────────────────┘
```

See [docs/isa_spec.md](docs/isa_spec.md) for the full instruction set and
memory map, and [docs/design_decisions.md](docs/design_decisions.md) for the
reasoning behind each major choice (multi-cycle vs. pipelined, the
`dmem_re_early` signal, why `ST`'s operand order is a known trap, etc.).

## Modules

| File | What it is |
|---|---|
| `src/alu8.v` | Combinational ALU: ADD, SUB, AND, with Z/C flags |
| `src/regfile8.v` | 8 x 8-bit register file, 2 read ports, 1 write port |
| `src/prog_mem.v` | 256 x 16-bit program memory (loads a `$readmemh` file) |
| `src/data_mem.v` | 256-byte data RAM |
| `src/risc8_core.v` | The CPU: fetch/decode/execute/mem/writeback FSM |
| `src/sync_fifo.v` | Parameterizable synchronous FIFO (depth, width) |
| `src/baud_gen.v` | Generates the UART bit-rate and 16x oversample strobes |
| `src/uart_tx.v` | UART transmitter, 8N1 |
| `src/uart_rx.v` | UART receiver, 16x oversampled, 2-flop input synchronizer |
| `src/risc8_top.v` | Top-level SoC: wires the above together with address decode |
| `scripts/asm.py` | A small two-pass assembler for this ISA |

## Seeing it actually work

A short, real signal trace from `test_risc8_top.py`, captured while the SoC
echoes the byte `0x41` ('A'). This is the CPU finishing its read of the RX
FIFO (address `0xFE` = `UART_DATA`) and writing the echoed byte back out:

```
  cyc rx_in rx_valid core_addr core_we tx_start tx_out  note
----------------------------------------------------------------------
  624     1        0      0xfe       0        0      1   <- CPU reads UART_DATA (pops RX FIFO)
  625     1        0      0xfe       0        0      1
  ...
  631     1        0      0xfe       1        0      1   <- core_we=1: byte written somewhere
  632     1        0      0x00       0        0      1
  633     1        0      0x00       0        0      1
  634     1        0      0x00       0        1      1   <- core_we=1 again: TX FIFO push, tx_start=1 same cycle
  635     1        0      0xff       0        0      1   <- CPU back to polling UART_STATUS
```

The full 641-cycle trace (bit-by-bit RX framing through to the TX arbiter
firing) is in [docs/echo_trace.txt](docs/echo_trace.txt), and can be
regenerated any time with `test/_trace_capture.py` (a throwaway debug
testbench, not part of the pass/fail suite) via `MODULE=_trace_capture make`
from `test/`.

## Verification

Run everything:
```bash
cd test
for m in test_alu8 test_regfile8 test_sync_fifo test_uart test_risc8_top; do
  MODULE=$m make
done
```
Requires Icarus Verilog and `pip install cocotb`.

| Suite | Tests | What it covers |
|---|---|---|
| `test_alu8` | 5 | ADD/SUB/AND, exhaustive zero-flag check, 500 random cases |
| `test_regfile8` | 4 | Reset, write/read, independent dual ports, 200 random writes |
| `test_sync_fifo` | 6 | Empty/full flags, fill-to-full, ignored writes-while-full and reads-while-empty, 300-step randomized wraparound scoreboard |
| `test_uart` | 5 | Loopback (known + 30 random bytes), back-to-back frames with no idle gap, bad-stop-bit frame-error injection |
| `test_risc8_top` | 3 | **Full system**: the real UART-echo program, assembled by `scripts/asm.py`, running on actual serial pins (no internal pokes) |

### Bugs this process actually found

Documented here on purpose: finding and fixing these with simulation (rather
than catching none, or catching them by luck) is the actual point of writing
tests, and it's worth being able to describe each one concretely.

1. **ISA encoding too narrow.** The first draft of the instruction set used
   an 8-bit word with a 3-bit immediate, which could not address the UART
   registers at all. Caught while writing the spec, before any RTL — by
   checking the encoding against a concrete worked example, not by
   assuming it would be fine.
2. **`ST`'s reversed operand order.** `ST [rs2], rd` is the one R-type
   mnemonic whose assembly syntax puts the address operand before the value
   operand. A hand-encoded test program got this backwards, and so,
   separately, did the first version of `scripts/asm.py`. Both were caught
   by tracing the actual memory address driven in simulation, not by code
   review. See docs/isa_spec.md's "Operand order warning".
3. **Missing read-enable timing signal.** The core originally exposed only
   a write-enable to the data bus. A peripheral with a *registered* read
   (the RX FIFO) needs its pop issued one cycle earlier than a
   combinational-read memory does, or its output arrives a cycle too late.
   Fixed by adding a dedicated `dmem_re_early` signal; see
   docs/design_decisions.md.
4. **TX arbiter read-before-write race.** `tx_start_r <= 1'b1;
   tx_data_r <= tx_fifo_rdata;` in the same always block meant `uart_tx`
   latched the byte that was about to become current, not the one that
   already was -- the TX FIFO's actual output was valid, but the signal
   feeding `uart_tx` lagged it by a cycle. Found by tracing `tx_start`,
   `tx_data_r` and `tx_fifo_rdata` at the exact instant the start pulse
   fired. Fixed by feeding `uart_tx` directly from the FIFO's own
   (already-valid) output instead of re-registering it.
5. **A genuine infinite loop in a testbench.** An early FIFO wraparound
   test tracked in-flight reads with ad hoc list bookkeeping that left
   exactly one entry permanently stuck during the drain phase. Caught by
   the simulation process actually hanging at 100% CPU with no output, not
   by reading the code -- a reminder that a test can have bugs as real as
   the RTL's.
6. **Testbench event-ordering race on `RisingEdge(signal)`.** Two signals
   updated in the same clocked block, on the same edge, were checked by
   waiting on one with `RisingEdge()` then reading the other immediately --
   racy against simulator event ordering. Fixed by polling `dut.clk` and
   checking both values together instead.

## Toolchain

All simulation runs on free, open tools: Icarus Verilog, cocotb, Verilator
(lint only). No installation beyond `pip install cocotb` and a package
manager install of `iverilog`/`verilator`.

## What this does not include (by design, not by accident)

- **No pipelining.** Multi-cycle keeps every instruction's behavior easy to
  trace in a waveform; a pipeline needs hazard detection, a genuinely
  separate design problem.
- **No interrupts.** The CPU polls `UART_STATUS`; an interrupt-driven
  version would need an interrupt controller and a different control FSM.
- **No zero-gap back-to-back UART transmission.** `uart_tx` needs one full
  idle cycle of `tx_busy == 0` before it will accept a new `tx_start` right
  after the previous frame -- see design_decisions.md.
- **No physical layout (RTL/simulation only).** This project stays at the
  simulation level deliberately; see docs/design_decisions.md for why that's
  the right scope here, and what a synthesis/physical-implementation
  extension would add.

License: Apache-2.0

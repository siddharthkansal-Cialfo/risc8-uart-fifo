# Design decisions

Reasoning behind the non-obvious choices, written so they can be defended in
an interview, not just stated.

## Multi-cycle, not pipelined

Each instruction runs through FETCH → DECODE → EXEC → (MEM for loads) →
WRITEBACK, one state per clock. A pipeline overlaps these stages across
instructions for throughput, but it introduces real hazards: a `LD` followed
immediately by an instruction using that register needs forwarding or a
stall, and a taken branch needs a flush. Those are legitimate, separate
engineering problems. Multi-cycle keeps every instruction's full behavior
visible in a handful of clock edges on a waveform, which is the right
trade-off for a first CPU design meant to be fully understood, not the right
trade-off for a product.

## 16-bit instruction word on an "8-bit" CPU

The *data path* and registers are 8-bit; the instruction word is 16-bit.
This is completely standard for small 8-bit microcontrollers (PIC and AVR
both use wider instruction words than their data width) -- the names refer
to the data width, not the instruction width. The first draft of this ISA
tried to force 8-bit instructions and could not fit a usable immediate
alongside an opcode and two register fields; rather than quietly hack around
that (e.g. a two-instruction "load high / load low" sequence for every
constant), the encoding was widened to 16 bits so `LDI` can load a full byte
in one instruction.

## Why `ST`'s operand order is backwards from every other R-type op

`ST [rs2], rd` reads naturally in English ("store rd to the address in
rs2"), but it's the only R-type mnemonic where the address operand comes
first in the assembly syntax. This bit two different things during
development (a hand-encoded test program and the assembler itself), both
caught by tracing the actual memory address driven in simulation rather than
by eye. It's called out explicitly in docs/isa_spec.md precisely because it
is easy to get wrong a third time.

## `dmem_re_early`: why one read-enable signal wasn't enough

`risc8_core` drives `dmem_addr` combinationally from the selected register's
*value* at all times, regardless of the current instruction -- there's no
cycle where that bus is "don't care". A plain RAM (`data_mem.v`) is fine
with that: its read is also combinational, so whatever address happens to be
present always has valid data behind it.

A FIFO is different. `sync_fifo`'s `rd_data` is a *registered* output: it
only reflects a given `rd_en` pulse on the clock edge *after* that pulse.
If the RX FIFO's pop were gated only on "the core is addressing 0xFE right
now" (true throughout `EXEC` and into `MEM`), the FIFO's output would still
be one cycle stale by the time the core's `MEM` state actually samples
`dmem_rdata`.

The fix: the core exposes `dmem_re_early`, asserted one cycle *before*
`dmem_re` -- during `EXEC`, when the core has just decided it's executing a
`LD` and is about to move into `MEM` next cycle. The top level pops the RX
FIFO on `dmem_re_early`, so the FIFO's registered output is already valid by
the time the core's `MEM` state reads it. `dmem_re` (without "early") is
still exposed for a future peripheral that wants to know precisely when the
core samples the bus, even though nothing in this design currently needs it.

This is the same class of problem as a one-cycle memory read latency in any
real bus protocol (AXI, Wishbone, etc.) -- it's introduced here deliberately,
at a small enough scale to reason about completely, rather than avoided.

## Why the TX arbiter reads the FIFO's output directly, not through a register

A byte waiting in the TX FIFO has to be popped, then handed to `uart_tx` via
`tx_start`/`tx_data`. The natural-looking code --

```verilog
tx_data_r  <= tx_fifo_rdata;
tx_start_r <= 1'b1;
```

-- looks like it captures the FIFO's output and starts a frame with it on
the same cycle. It doesn't: both are non-blocking assignments, so neither
takes effect until the *next* clock edge, and `uart_tx` samples `tx_data` on
the exact edge `tx_start` is asserted -- which is this same cycle, using the
*old* value of `tx_data_r`, one byte behind. The fix is to skip the extra
register and feed `uart_tx` from `tx_fifo_rdata` directly: by the cycle the
arbiter asserts `tx_start`, that signal is already valid combinationally
(the FIFO registered it on the pop from the previous cycle), so there's no
need to re-register it a second time -- doing so only adds the race.

## No interrupts, polled I/O only

The CPU checks `UART_STATUS` in a loop. An interrupt-driven design would let
the CPU do other work between bytes, but needs an interrupt controller, a
way to save/restore PC and flags, and a different control FSM shape. Left
out deliberately as a named next step, not a silent gap.

## No physical implementation (RTL/simulation only)

Earlier drafts of this kind of project (see the CAN controller project
discussed before this one) included a full synthesis-to-GDSII flow on an
open-source process. For this project the right scope is RTL design and
verification done thoroughly and genuinely understood, not an additional
impressive-looking pipeline stage bolted on. A synthesis/STA pass (Yosys +
OpenLane/Tiny Tapeout, as in the CAN project) is a reasonable next extension
once the RTL itself is completely solid.

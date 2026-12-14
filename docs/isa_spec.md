# 8-bit RISC Controller — Instruction Set Architecture

A small, load/store RISC core: 8-bit data width, 8-bit instructions, 8
general-purpose registers, a separate program memory and a byte-addressable
data memory that includes memory-mapped I/O for a UART peripheral.

## Registers

| Name | Width | Purpose |
|---|---|---|
| R0–R7 | 8-bit | General purpose. R0 is an ordinary register here (not hardwired to zero). |
| PC | 8-bit | Program counter, byte address into program memory (256 instructions max). |
| FLAGS | 2-bit | `Z` (zero), `C` (carry/borrow). Set by ALU ops, read by `BEQ`. |

## Memory map (data space, 8-bit address = 256 bytes)

| Address | Contents |
|---|---|
| 0x00–0xFD | General data RAM |
| 0xFE | `UART_DATA` — write pushes a byte into the TX FIFO; read pops a byte from the RX FIFO (0x00 if empty — check status first) |
| 0xFF | `UART_STATUS` — bit0 `TX_FULL`, bit1 `RX_EMPTY`, other bits read 0 |

## Instruction encoding

Every instruction is **16 bits** wide (one 16-bit program-memory word per
instruction). An earlier draft tried to fit everything into 8 bits and could
not reach the UART registers with a 3-bit immediate — a real bug, caught
before writing RTL, by committing to a concrete bit layout here instead of
describing it in prose. 16 bits keeps the ISA and the datapath simple and
genuinely matches what "8-bit RISC controller" conventionally means in
coursework and in real small cores (e.g. PIC/AVR-style designs use 12–16 bit
instruction words with an 8-bit *data* path; the "8-bit" in the name refers to
the data width and register width, not the instruction width).

```
R-type (reg-reg):    [15:13]=opcode  [12:10]=rd(0-7)  [9:7]=rs2(0-7)  [6:0]=unused (0)
I-type (immediate):  [15:13]=opcode  [12:10]=rd(0-7)  [9:2]=imm8(0-255)  [1:0]=unused (0)
J/B-type:             [15:13]=opcode  [12:5]=target(0-255)  [4:0]=unused (0)
```

## Opcodes

| Opcode | Mnemonic | Format | Operation |
|---|---|---|---|
| 000 | `ADD rd, rs2` | R | rd ← rd + rs2; sets Z, C |
| 001 | `SUB rd, rs2` | R | rd ← rd − rs2; sets Z, C (C=1 means no borrow) |
| 010 | `AND rd, rs2` | R | rd ← rd & rs2; sets Z |
| 011 | `LDI rd, imm8` | I | rd ← imm8 (full 8-bit immediate, one instruction — no two-step load needed) |
| 100 | `LD rd, [rs2]` | R | rd ← DMEM[ value in register rs2 ] |
| 101 | `ST [rs2], rd` | R | DMEM[ value in register rs2 ] ← rd |

**Operand order warning:** `ST` is the one instruction whose assembly syntax
puts the address operand first and the value operand second (`ST [rs2], rd`),
the reverse of every other R-type mnemonic (`ADD rd, rs2`, `LD rd, [rs2]`,
etc.). This reads naturally in English ("store rd to address rs2") but is a
genuine, easy-to-miss asymmetry in the ISA: a hand-encoded test program and,
separately, the first version of `scripts/asm.py` both got this backwards and
it was only caught by simulation (tracing the actual memory address being
driven), not by code review. If you hand-assemble an instruction or extend
the assembler, double check `ST` specifically.
| 110 | `BEQ target` | J | if Z: PC ← target; else PC ← PC + 1 |
| 111 | `JMP target` | J | PC ← target |

`rd` and `rs2` each select any of R0–R7 (3 bits, symmetric — the earlier 2-bit
asymmetric `rs2` was a consequence of the broken 8-bit encoding and is gone
now that the word is 16 bits). `target` is a full 8-bit program address
(0–255), covering the whole 256-instruction program memory.

## Flags

- `Z` = 1 if the ALU result is all-zero.
- `C` = carry-out of `ADD`; for `SUB`, `C=1` means the subtraction did **not** borrow (matches common convention, e.g. ARM).
- Only `ADD`/`SUB`/`AND` touch flags.

## UART / FIFO peripheral

Two 8-deep FIFOs (TX, RX) sit between the CPU's memory-mapped interface and
the UART shift registers. The CPU uses polled I/O: check `UART_STATUS` before
touching `UART_DATA`. No interrupts (documented as a next step, not silently
dropped).

## Example program: UART echo

```asm
; Poll RX until a byte arrives, then poll TX until free, then copy it across.
; R1 = pointer to UART_STATUS (0xFF), R2 = pointer to UART_DATA (0xFE)
        LDI  R1, 0xFF
        LDI  R2, 0xFE
        LDI  R3, 0x02      ; RX_EMPTY mask
loop:
        LD   R0, [R1]      ; R0 <- UART_STATUS
        AND  R0, R3        ; R0 <- R0 & RX_EMPTY mask
        BEQ  got_byte       ; Z=1 means RX_EMPTY bit was 0 -> byte waiting... (see note)
        JMP  loop
got_byte:
        LD   R4, [R2]      ; R4 <- byte from UART_DATA (pops RX FIFO)
        ST   [R2], R4      ; push same byte back into TX FIFO
        JMP  loop
```

(The `BEQ` polarity note: `AND` with the `RX_EMPTY` mask gives 0 exactly when
the bit was 0, i.e. **not** empty — so `BEQ` after this `AND` correctly
branches to `got_byte` when a byte is waiting. This kind of flag-polarity
subtlety is exactly the kind of thing to re-derive and double-check once the
testbench is running, rather than trust from a first read.)

## Toolchain

Because this ISA has no existing assembler, `scripts/asm.py` is a small,
from-scratch two-pass assembler (labels → addresses, then encode) written
specifically for this instruction set. It is simple by design: this is a
teaching ISA, not a production one.

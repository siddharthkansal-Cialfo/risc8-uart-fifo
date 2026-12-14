# SPDX-FileCopyrightText: © 2026 Siddharth Kansal
# SPDX-License-Identifier: Apache-2.0
"""Python reference model for alu8 and the ST/LD address convention.

Used by cocotb tests as the "expected" side of a scoreboard comparison.
Kept intentionally small: it mirrors exactly the ops this ISA has, not a
general CPU simulator.
"""


def alu(op, a, b):
    """op: 0=ADD 1=SUB 2=AND. Returns (result, zero, carry)."""
    a &= 0xFF
    b &= 0xFF
    if op == 0:
        wide = a + b
        result = wide & 0xFF
        carry = 1 if wide > 0xFF else 0
    elif op == 1:
        wide = a - b
        result = wide & 0xFF
        carry = 0 if wide < 0 else 1   # 1 = no borrow
    elif op == 2:
        result = a & b
        carry = 0
    else:
        raise ValueError(op)
    zero = 1 if result == 0 else 0
    return result, zero, carry

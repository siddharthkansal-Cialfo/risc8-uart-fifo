#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Minimal two-pass assembler for the 8-bit RISC core (see docs/isa_spec.md).

Usage: python3 asm.py program.asm -o program.hex
The .hex output is $readmemh-compatible (one 16-bit hex word per line),
suitable for prog_mem.v's INIT_FILE parameter.

This is a small, from-scratch assembler for a teaching ISA -- it supports
exactly the 8 opcodes in docs/isa_spec.md, labels, and comments (";" to
end of line). It deliberately does not try to be a general-purpose tool.
"""
import argparse
import re
import sys

OPCODES = {
    "ADD": ("R", 0b000), "SUB": ("R", 0b001), "AND": ("R", 0b010),
    "LDI": ("I", 0b011), "LD": ("R", 0b100), "ST": ("R", 0b101),
    "BEQ": ("J", 0b110), "JMP": ("J", 0b111),
}


def reg(tok):
    tok = tok.strip().upper()
    m = re.fullmatch(r"R([0-7])", tok)
    if not m:
        raise ValueError(f"bad register '{tok}' (expected R0-R7)")
    return int(m.group(1))


def imm(tok):
    tok = tok.strip()
    val = int(tok, 0)
    if not (0 <= val <= 255):
        raise ValueError(f"immediate {val} out of range 0-255")
    return val


def strip_brackets(tok):
    tok = tok.strip()
    if tok.startswith("[") and tok.endswith("]"):
        return tok[1:-1]
    return tok


def parse_line(line):
    line = line.split(";", 1)[0].strip()
    if not line:
        return None, None, []
    label = None
    m = re.match(r"^(\w+):\s*(.*)$", line)
    if m:
        label, line = m.group(1), m.group(2).strip()
        if not line:
            return label, None, []
    parts = re.split(r"[,\s]+", line, maxsplit=1)
    mnem = parts[0].upper()
    rest = parts[1] if len(parts) > 1 else ""
    operands = [strip_brackets(o) for o in re.split(r"\s*,\s*", rest) if o.strip()] if rest else []
    return label, mnem, operands


def assemble(lines):
    # pass 1: addresses of labels
    labels = {}
    addr = 0
    parsed = []
    for raw in lines:
        label, mnem, ops = parse_line(raw)
        if label:
            labels[label] = addr
        if mnem:
            parsed.append((mnem, ops))
            addr += 1

    # pass 2: encode
    words = []
    for mnem, ops in parsed:
        if mnem not in OPCODES:
            raise ValueError(f"unknown mnemonic '{mnem}'")
        fmt, op = OPCODES[mnem]
        if fmt == "R":
            # Every R-type instruction except ST writes "MNEM rd, rs2" (rd
            # first). ST is documented and written the other way round --
            # "ST [rs2], rd" (address operand first, value operand second) --
            # because that reads naturally as "store rd TO [rs2]". An earlier
            # version of this assembler always took ops[0]=rd, ops[1]=rs2
            # regardless of mnemonic, which silently swapped ST's two fields
            # (same class of bug as a hand-encoded test program hit earlier --
            # found here by cross-checking this assembler's own output
            # against that already-proven-correct hand encoding, word for
            # word, rather than trusting either one alone).
            if mnem == "ST":
                rs2 = reg(ops[0])
                rd = reg(ops[1])
            else:
                rd = reg(ops[0])
                rs2 = reg(ops[1])
            word = (op << 13) | (rd << 10) | (rs2 << 7)
        elif fmt == "I":
            rd = reg(ops[0])
            val = imm(ops[1])
            word = (op << 13) | (rd << 10) | (val << 2)
        elif fmt == "J":
            target = ops[0]
            target_addr = labels[target] if target in labels else imm(target)
            word = (op << 13) | (target_addr << 5)
        else:
            raise AssertionError
        words.append(word & 0xFFFF)
    return words


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source")
    ap.add_argument("-o", "--output", required=True)
    args = ap.parse_args()
    with open(args.source) as f:
        lines = f.readlines()
    words = assemble(lines)
    with open(args.output, "w") as f:
        for w in words:
            f.write(f"{w:04x}\n")
    print(f"assembled {len(words)} instructions -> {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()

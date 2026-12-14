; UART echo program -- see docs/isa_spec.md "Example program" for the
; annotated walk-through. R1=UART_STATUS ptr, R2=UART_DATA ptr, R3=RX_EMPTY mask.
        LDI  R1, 0xFF
        LDI  R2, 0xFE
        LDI  R3, 0x02
loop:
        LD   R0, [R1]
        AND  R0, R3
        BEQ  got_byte
        JMP  loop
got_byte:
        LD   R4, [R2]
        ST   [R2], R4
        JMP  loop

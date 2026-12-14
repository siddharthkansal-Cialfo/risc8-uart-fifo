/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * prog_mem - 256 x 16-bit program memory (ROM-like; loaded via $readmemh in
 * simulation, or pre-initialized for synthesis). Combinational read: the
 * control FSM already spends a dedicated FETCH cycle, so there's no need to
 * register this read separately.
 */

`default_nettype none

module prog_mem #(
    parameter INIT_FILE = ""
) (
    input  wire [7:0]  addr,
    output wire [15:0] instr
);

  reg [15:0] mem [0:255];

  initial begin
    if (INIT_FILE != "") $readmemh(INIT_FILE, mem);
  end

  assign instr = mem[addr];

endmodule

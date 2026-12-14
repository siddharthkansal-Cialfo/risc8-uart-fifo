/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * regfile8 - 8 x 8-bit general-purpose register file (R0-R7).
 * Two combinational read ports (rd, rs2 selected independently), one
 * synchronous write port. R0 is an ordinary register here, not wired to 0
 * (documented ISA choice, see docs/isa_spec.md).
 */

`default_nettype none

module regfile8 (
    input  wire       clk,
    input  wire       rst_n,      // synchronous, active low: clears all regs

    input  wire [2:0] rd_sel,     // "rd" field: read port A (also the write target)
    input  wire [2:0] rs2_sel,    // "rs2" field: read port B
    output wire [7:0] rd_data,
    output wire [7:0] rs2_data,

    input  wire       we,
    input  wire [7:0] wr_data
);

  reg [7:0] regs [0:7];

  // Unrolled, not a for-loop: 8 registers is small enough that a real
  // register file resetting every entry in one cycle is both realistic and
  // synthesizable. (Some lint/synthesis tools do not support a delayed
  // per-element array assignment inside a for loop; data_mem.v's 256-entry
  // RAM takes the opposite, documented choice instead -- see its comment --
  // because resetting that many entries in one cycle is not realistic for
  // RAM.)
  always @(posedge clk) begin
    if (!rst_n) begin
      regs[0] <= 8'd0; regs[1] <= 8'd0; regs[2] <= 8'd0; regs[3] <= 8'd0;
      regs[4] <= 8'd0; regs[5] <= 8'd0; regs[6] <= 8'd0; regs[7] <= 8'd0;
    end else if (we) begin
      regs[rd_sel] <= wr_data;
    end
  end

  assign rd_data  = regs[rd_sel];
  assign rs2_data = regs[rs2_sel];

endmodule

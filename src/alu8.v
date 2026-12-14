/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * alu8 - combinational 8-bit ALU for the RISC core.
 * op encoding matches the opcode field directly (000=ADD, 001=SUB, 010=AND)
 * so the control unit can pass the opcode straight through with no decode.
 */

`default_nettype none

module alu8 (
    input  wire [2:0] op,       // 000=ADD 001=SUB 010=AND (others unused by ALU)
    input  wire [7:0] a,
    input  wire [7:0] b,
    output reg  [7:0] result,
    output wire       zero,     // result == 0
    output reg        carry     // ADD: carry-out. SUB: 1 = no borrow. AND: 0.
);

  localparam OP_ADD = 3'b000,
             OP_SUB  = 3'b001,
             OP_AND  = 3'b010;

  reg [8:0] wide;   // 9-bit to catch carry/borrow

  always @(*) begin
    case (op)
      OP_ADD: begin
        wide   = {1'b0, a} + {1'b0, b};
        result = wide[7:0];
        carry  = wide[8];
      end
      OP_SUB: begin
        wide   = {1'b0, a} - {1'b0, b};
        result = wide[7:0];
        carry  = ~wide[8];   // wide[8]=1 means it borrowed (went negative)
      end
      OP_AND: begin
        result = a & b;
        carry  = 1'b0;
      end
      default: begin
        result = 8'd0;
        carry  = 1'b0;
      end
    endcase
  end

  assign zero = (result == 8'd0);

endmodule

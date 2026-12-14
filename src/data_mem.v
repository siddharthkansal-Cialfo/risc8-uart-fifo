/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * data_mem - 256-byte data RAM, synchronous write / combinational read.
 * Addresses 0xFE/0xFF are NOT stored here -- the top level intercepts those
 * and routes them to the UART peripheral instead (see risc8_top.v), so this
 * module only ever sees addr 0x00-0xFD in normal operation. It still stores
 * harmlessly if addressed outside that range in isolated unit tests.
 */

`default_nettype none

module data_mem (
    input  wire       clk,
    input  wire       rst_n,     // synchronous, active low

    input  wire [7:0] addr,
    output wire [7:0] rd_data,

    input  wire       we,
    input  wire [7:0] wr_data
);

  reg [7:0] mem [0:255];

  // No full-array reset: 256 entries reset in one cycle is both unrealistic
  // for real RAM (SRAM doesn't clear itself) and unsupported by some lint
  // tools as a delayed per-element loop assignment. The CPU and testbenches
  // never rely on RAM being zero after reset -- programs that need a known
  // value write it explicitly first.
  always @(posedge clk) begin
    if (rst_n && we) begin
      mem[addr] <= wr_data;
    end
  end

  assign rd_data = mem[addr];

endmodule

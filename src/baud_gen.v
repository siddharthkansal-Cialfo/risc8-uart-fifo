/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * baud_gen - generates the bit-rate strobe (for TX) and the 16x oversample
 * strobe (for RX) from the system clock.
 *
 * DIVISOR = clk_hz / (16 * baud_rate), rounded to nearest. Example: a 50 MHz
 * clock at 115200 baud -> DIVISOR = 50_000_000 / (16*115200) = 27 (approx).
 * `os_tick` pulses every DIVISOR clk cycles; `baud_tick` pulses every 16th
 * os_tick, i.e. once per bit period. Passed as a parameter so the testbench
 * can use a tiny divisor and keep simulations fast.
 */

`default_nettype none

module baud_gen #(
    parameter DIVISOR = 27   // clk cycles per oversample tick (16x bit rate)
) (
    input  wire clk,
    input  wire rst_n,       // synchronous, active low
    output reg  os_tick,     // one cycle pulse every DIVISOR clk cycles
    output reg  baud_tick    // one cycle pulse every 16 os_ticks (= 1 bit period)
);

  localparam CNT_W = $clog2(DIVISOR);

  reg [CNT_W-1:0] div_cnt;
  reg [3:0]       os_cnt;

  always @(posedge clk) begin
    if (!rst_n) begin
      div_cnt   <= 0;
      os_cnt    <= 4'd0;
      os_tick   <= 1'b0;
      baud_tick <= 1'b0;
    end else begin
      os_tick   <= 1'b0;
      baud_tick <= 1'b0;
      if (div_cnt == DIVISOR - 1) begin
        div_cnt <= 0;
        os_tick <= 1'b1;
        if (os_cnt == 4'd15) begin
          os_cnt    <= 4'd0;
          baud_tick <= 1'b1;
        end else begin
          os_cnt <= os_cnt + 4'd1;
        end
      end else begin
        div_cnt <= div_cnt + 1'b1;
      end
    end
  end

endmodule

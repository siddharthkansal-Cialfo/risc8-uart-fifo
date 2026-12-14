/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * uart_rx - UART receiver, 8N1, 16x oversampling.
 *
 * Why 16x oversampling: the receiver has no clock from the transmitter, only
 * the line itself. Sampling once per bit time would sample too close to an
 * edge and risk reading garbage if the two clocks drift at all. Oversampling
 * at 16x the bit rate lets the receiver find the falling edge of the start
 * bit, then wait 8 more ticks (half a bit period) to land near the middle of
 * each bit -- the most stable place to sample, farthest from both edges.
 *
 * `os_tick` must pulse at 16x the UART bit rate (see baud_gen.v).
 */

`default_nettype none

module uart_rx (
    input  wire       clk,
    input  wire       rst_n,     // synchronous, active low
    input  wire       os_tick,   // oversample strobe, 16x bit rate
    input  wire       rx,        // serial line in (idle = 1)

    output reg  [7:0] rx_data,
    output reg        rx_valid,  // one-cycle pulse: rx_data holds a new byte
    output reg        frame_err  // sticky: stop bit was not 1 on the last byte
);

  localparam IDLE  = 2'd0,
             START  = 2'd1,
             DATA   = 2'd2,
             STOP   = 2'd3;

  reg [1:0] state;
  reg [3:0] os_cnt;    // 0-15 counter within one bit period
  reg [2:0] bit_idx;
  reg [7:0] shift;

  // 2-flop synchronizer: `rx` comes from outside this clock's control (a real
  // external line), so it is treated as asynchronous input even though this
  // single-module testbench drives it synchronously -- the hardware must be
  // safe either way. This is the metastability-avoidance pattern used at any
  // chip boundary.
  reg rx_meta, rx_sync;
  always @(posedge clk) begin
    if (!rst_n) begin
      rx_meta <= 1'b1;
      rx_sync <= 1'b1;
    end else begin
      rx_meta <= rx;
      rx_sync <= rx_meta;
    end
  end

  always @(posedge clk) begin
    if (!rst_n) begin
      state     <= IDLE;
      os_cnt    <= 4'd0;
      bit_idx   <= 3'd0;
      shift     <= 8'd0;
      rx_valid  <= 1'b0;
      frame_err <= 1'b0;
    end else begin
      rx_valid <= 1'b0;   // default: pulse for exactly one cycle

      case (state)
        IDLE: begin
          if (!rx_sync) begin           // falling edge: candidate start bit
            os_cnt <= 4'd0;
            state  <= START;
          end
        end

        START: if (os_tick) begin
          if (os_cnt == 4'd7) begin
            // half a bit period in: sample the middle of the start bit
            if (!rx_sync) begin
              os_cnt  <= 4'd0;
              bit_idx <= 3'd0;
              state   <= DATA;
            end else begin
              state <= IDLE;            // glitch, not a real start bit
            end
          end else begin
            os_cnt <= os_cnt + 4'd1;
          end
        end

        DATA: if (os_tick) begin
          if (os_cnt == 4'd15) begin    // one full bit period -> mid of next bit
            os_cnt         <= 4'd0;
            shift[bit_idx] <= rx_sync;
            if (bit_idx == 3'd7) state <= STOP;
            else                 bit_idx <= bit_idx + 3'd1;
          end else begin
            os_cnt <= os_cnt + 4'd1;
          end
        end

        STOP: if (os_tick) begin
          if (os_cnt == 4'd15) begin
            rx_data   <= shift;
            rx_valid  <= 1'b1;
            frame_err <= ~rx_sync;      // stop bit should read 1 (idle)
            state     <= IDLE;
          end else begin
            os_cnt <= os_cnt + 4'd1;
          end
        end

        default: state <= IDLE;
      endcase
    end
  end

endmodule

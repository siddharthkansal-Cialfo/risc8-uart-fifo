/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * uart_top_tb_wrap - thin wrapper tying baud_gen + uart_tx + uart_rx into one
 * module with a flat port list, purely so cocotb (which attaches to one
 * top-level module) can drive/observe all three at once without needing
 * Verilog instance-path access for every signal.
 */
`default_nettype none

module uart_top_tb_wrap #(
    parameter DIVISOR = 4
) (
    input  wire       clk,
    input  wire       rst_n,

    input  wire       tx_start,
    input  wire [7:0] tx_data,
    output wire       tx_busy,
    output wire       tx_line,     // the raw serial line driven by uart_tx

    input  wire       rx_line,     // drive this directly to test uart_rx standalone
    output wire [7:0] rx_data,
    output wire       rx_valid,
    output wire       rx_frame_err,

    output wire       os_tick,
    output wire       baud_tick
);

  baud_gen #(.DIVISOR(DIVISOR)) u_baud (
      .clk(clk), .rst_n(rst_n), .os_tick(os_tick), .baud_tick(baud_tick));

  uart_tx u_tx (
      .clk(clk), .rst_n(rst_n), .baud_tick(baud_tick),
      .tx_start(tx_start), .tx_data(tx_data), .tx(tx_line), .tx_busy(tx_busy));

  uart_rx u_rx (
      .clk(clk), .rst_n(rst_n), .os_tick(os_tick), .rx(rx_line),
      .rx_data(rx_data), .rx_valid(rx_valid), .frame_err(rx_frame_err));

endmodule

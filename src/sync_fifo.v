/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * sync_fifo - parameterizable synchronous FIFO.
 *
 * Single clock domain (both read and write side use `clk`), so no gray-code
 * pointers or CDC synchronizers are needed here -- this is deliberately the
 * simple case. (A UART TX/RX FIFO crossing from a CPU clock to a bit-rate
 * clock domain would need that; documented as a next step, not silently
 * skipped -- see docs/README.md Design decisions.)
 *
 * DEPTH must be a power of two. Full/empty are distinguished with one extra
 * pointer bit (the standard "one extra bit" trick), not by wasting a slot.
 */

`default_nettype none

module sync_fifo #(
    parameter WIDTH = 8,
    parameter DEPTH = 8          // must be a power of 2
) (
    input  wire             clk,
    input  wire             rst_n,     // synchronous, active low

    input  wire             wr_en,
    input  wire [WIDTH-1:0]  wr_data,
    output wire              full,

    input  wire             rd_en,
    output reg  [WIDTH-1:0]  rd_data,
    output wire              empty
);

  localparam PTR_W = $clog2(DEPTH);

  reg [WIDTH-1:0] mem [0:DEPTH-1];

  // PTR_W+1 bits: top bit is the "wrap" bit used to tell full from empty.
  reg [PTR_W:0] wr_ptr;
  reg [PTR_W:0] rd_ptr;

  wire [PTR_W-1:0] wr_addr = wr_ptr[PTR_W-1:0];
  wire [PTR_W-1:0] rd_addr = rd_ptr[PTR_W-1:0];

  assign empty = (wr_ptr == rd_ptr);
  assign full  = (wr_ptr[PTR_W-1:0] == rd_ptr[PTR_W-1:0]) &&
                 (wr_ptr[PTR_W]     != rd_ptr[PTR_W]);

  wire do_write = wr_en & ~full;
  wire do_read  = rd_en & ~empty;

  always @(posedge clk) begin
    if (!rst_n) begin
      wr_ptr <= 0;
    end else if (do_write) begin
      mem[wr_addr] <= wr_data;
      wr_ptr       <= wr_ptr + 1'b1;
    end
  end

  always @(posedge clk) begin
    if (!rst_n) begin
      rd_ptr  <= 0;
      rd_data <= {WIDTH{1'b0}};
    end else if (do_read) begin
      rd_data <= mem[rd_addr];
      rd_ptr  <= rd_ptr + 1'b1;
    end
  end

endmodule

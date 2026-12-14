/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * risc8_top - integrates risc8_core + data_mem + two sync_fifo (TX/RX) +
 * uart_tx/uart_rx/baud_gen into one small SoC, per docs/isa_spec.md's
 * memory map:
 *   0x00-0xFD : data_mem
 *   0xFE      : UART_DATA  (write -> push TX FIFO; read -> pop RX FIFO)
 *   0xFF      : UART_STATUS (bit0 TX_FULL, bit1 RX_EMPTY)
 *
 * Address decode happens here, in the glue, not inside risc8_core.v or
 * data_mem.v -- each of those stays reusable on its own. This is a common,
 * deliberate RISC SoC pattern: the core doesn't know peripherals exist, a
 * decoder in the top level routes it.
 */

`default_nettype none

module risc8_top #(
    parameter PROG_INIT_FILE = "",
    parameter BAUD_DIVISOR   = 27     // see baud_gen.v
) (
    input  wire clk,
    input  wire rst_n,      // synchronous, active low

    input  wire uart_rx_in,
    output wire uart_tx_out,

    // test/debug visibility signals, not part of the CPU's own memory map:
    // real hardware could tie these to spare pins or ignore them.
    output wire dbg_rx_frame_err,
    output wire dbg_rx_fifo_overrun   // RX FIFO was full when a new byte arrived (byte lost)
);

  // ---- program memory + core ----
  wire [7:0]  pmem_addr;
  wire [15:0] pmem_instr;
  prog_mem #(.INIT_FILE(PROG_INIT_FILE)) u_pmem (
      .addr(pmem_addr), .instr(pmem_instr));

  wire [7:0] core_addr;
  wire [7:0] core_rdata;
  wire       core_we;
  wire [7:0] core_wdata;
  wire       core_re_early;
  // verilator lint_off UNUSEDSIGNAL
  wire       core_re;   // not needed by any peripheral here (data_mem is
                         // combinational-read and the FIFOs use the "early"
                         // signal instead); kept connected rather than left
                         // dangling so the port is there if a future,
                         // registered-read peripheral needs it.
  // verilator lint_on UNUSEDSIGNAL

  risc8_core u_core (
      .clk(clk), .rst_n(rst_n),
      .pmem_addr(pmem_addr), .pmem_instr(pmem_instr),
      .dmem_addr(core_addr), .dmem_rdata(core_rdata),
      .dmem_we(core_we), .dmem_wdata(core_wdata),
      .dmem_re(core_re), .dmem_re_early(core_re_early)
  );

  // ---- address decode ----
  localparam ADDR_UART_DATA   = 8'hFE,
             ADDR_UART_STATUS = 8'hFF;

  wire sel_uart_data   = (core_addr == ADDR_UART_DATA);
  wire sel_uart_status = (core_addr == ADDR_UART_STATUS);
  wire sel_ram         = ~sel_uart_data & ~sel_uart_status;

  // ---- plain RAM ----
  wire [7:0] ram_rdata;
  data_mem u_dmem (
      .clk(clk), .rst_n(rst_n),
      .addr(core_addr), .rd_data(ram_rdata),
      .we(core_we & sel_ram), .wr_data(core_wdata)
  );

  // ---- TX path: core -> TX FIFO -> uart_tx ----
  wire       tx_fifo_full, tx_fifo_empty;
  wire [7:0] tx_fifo_rdata;
  wire       tx_pop;

  sync_fifo #(.WIDTH(8), .DEPTH(8)) u_tx_fifo (
      .clk(clk), .rst_n(rst_n),
      .wr_en(core_we & sel_uart_data), .wr_data(core_wdata), .full(tx_fifo_full),
      .rd_en(tx_pop), .rd_data(tx_fifo_rdata), .empty(tx_fifo_empty)
  );

  wire baud_tick, os_tick;
  baud_gen #(.DIVISOR(BAUD_DIVISOR)) u_baud (
      .clk(clk), .rst_n(rst_n), .os_tick(os_tick), .baud_tick(baud_tick));

  // Simple TX arbiter: whenever uart_tx_inst is idle and the FIFO has data,
  // pop one byte and kick off a frame.
  reg        tx_start_r;
  wire       tx_busy;

  reg tx_pop_r;
  assign tx_pop = tx_pop_r;

  localparam TXA_IDLE = 1'd0, TXA_WAIT = 1'd1;
  reg txa_state;

  always @(posedge clk) begin
    if (!rst_n) begin
      txa_state  <= TXA_IDLE;
      tx_start_r <= 1'b0;
      tx_pop_r   <= 1'b0;
    end else begin
      tx_start_r <= 1'b0;
      tx_pop_r   <= 1'b0;
      case (txa_state)
        TXA_IDLE: begin
          if (!tx_fifo_empty && !tx_busy) begin
            tx_pop_r  <= 1'b1;   // pop this cycle; data lands next cycle
            txa_state <= TXA_WAIT;
          end
        end
        TXA_WAIT: begin
          // tx_fifo_rdata is valid COMBINATIONALLY by this cycle (it was
          // registered on the edge that just happened, from last cycle's
          // pop). The bug this replaces: both of the lines below used
          // non-blocking assignment (`tx_data_r <= tx_fifo_rdata; tx_start_r
          // <= 1'b1;`), so tx_start_r (and the stale, not-yet-updated
          // tx_data_r) both only took effect on the FOLLOWING edge -- uart_tx
          // then latched tx_data on the very edge tx_start pulsed, capturing
          // the PREVIOUS byte's value instead of this one. Found by tracing
          // tx_fifo_rdata (correct) against tx_data_r (one cycle stale) at
          // the exact instant tx_start fired. Fix: start the frame with the
          // FIFO's live, already-valid output directly, not through a
          // register that lags by a cycle.
          tx_start_r <= 1'b1;
          txa_state  <= TXA_IDLE;
        end
        default: txa_state <= TXA_IDLE;
      endcase
    end
  end

  // tx_fifo_rdata is used directly (not through an extra register) because
  // it is already valid, combinationally, during TXA_WAIT -- see the
  // TXA_WAIT comment above for the bug this avoids.
  uart_tx u_tx (
      .clk(clk), .rst_n(rst_n), .baud_tick(baud_tick),
      .tx_start(tx_start_r), .tx_data(tx_fifo_rdata),
      .tx(uart_tx_out), .tx_busy(tx_busy)
  );

  // ---- RX path: uart_rx -> RX FIFO -> core ----
  wire [7:0] rx_byte;
  wire       rx_valid;

  uart_rx u_rx (
      .clk(clk), .rst_n(rst_n), .os_tick(os_tick), .rx(uart_rx_in),
      .rx_data(rx_byte), .rx_valid(rx_valid), .frame_err(dbg_rx_frame_err)
  );

  wire       rx_fifo_full, rx_fifo_empty;
  // A byte was ready from the line (rx_valid) but the FIFO was already full:
  // it is silently dropped (documented scope limit -- no flow control back
  // to the sender). Latching this, rather than just wiring the instantaneous
  // AND, means a test can catch a one-cycle overrun even if it isn't polling
  // every single cycle.
  reg dbg_overrun_r;
  always @(posedge clk) begin
    if (!rst_n) dbg_overrun_r <= 1'b0;
    else if (rx_valid && rx_fifo_full) dbg_overrun_r <= 1'b1;
  end
  assign dbg_rx_fifo_overrun = dbg_overrun_r;
  wire [7:0] rx_fifo_rdata;

  // Pop one cycle EARLY (dmem_re_early, asserted during S_EXEC of a LD),
  // so the FIFO's registered rd_data is already valid by the core's S_MEM
  // cycle when it actually samples dmem_rdata. Popping on a plain address
  // match (or even on dmem_re itself) would be one cycle too late -- see
  // the dmem_re_early comment in risc8_core.v for why this matters.
  wire rx_pop = core_re_early & sel_uart_data;

  sync_fifo #(.WIDTH(8), .DEPTH(8)) u_rx_fifo (
      .clk(clk), .rst_n(rst_n),
      .wr_en(rx_valid), .wr_data(rx_byte), .full(rx_fifo_full),
      .rd_en(rx_pop), .rd_data(rx_fifo_rdata), .empty(rx_fifo_empty)
  );

  // ---- mux data read back to the core ----
  wire [7:0] status_byte = {6'd0, rx_fifo_empty, tx_fifo_full};

  assign core_rdata = sel_uart_data   ? rx_fifo_rdata :
                      sel_uart_status ? status_byte    :
                                        ram_rdata;

endmodule

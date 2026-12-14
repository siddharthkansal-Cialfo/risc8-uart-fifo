/*
 * Copyright (c) 2026 Siddharth Kansal
 * SPDX-License-Identifier: Apache-2.0
 *
 * risc8_core - multi-cycle 8-bit RISC CPU (see docs/isa_spec.md).
 *
 * Deliberately multi-cycle, not pipelined: a pipeline adds hazard detection
 * (data/control hazards, forwarding or stalling) that is real, valuable
 * engineering but a different project in its own right. Multi-cycle keeps
 * every instruction's behavior easy to trace in a waveform -- the right
 * scope for a first CPU, and explicitly documented as a next step rather
 * than silently left out.
 *
 * Data memory interface is exposed at the top (dmem_addr/dmem_rd/dmem_we/
 * dmem_wdata) so risc8_top.v can intercept addresses 0xFE/0xFF for the UART
 * peripheral before they reach data_mem.v.
 */

`default_nettype none

module risc8_core (
    input  wire        clk,
    input  wire        rst_n,       // synchronous, active low

    // program memory
    output wire [7:0]  pmem_addr,
    input  wire [15:0] pmem_instr,

    // data memory / memory-mapped I/O (combinational read, like data_mem.v)
    output wire [7:0]  dmem_addr,
    input  wire [7:0]  dmem_rdata,
    output wire         dmem_we,
    output wire [7:0]  dmem_wdata,
    // one-cycle strobe: high only during the cycle a LD instruction actually
    // samples dmem_rdata (state S_MEM). dmem_addr is combinationally driven
    // by rs2_val on every cycle regardless of opcode, so a peripheral with
    // read side effects (like popping a FIFO) MUST gate on dmem_re, never on
    // address match alone -- an earlier draft of risc8_top.v got this wrong
    // and would have popped the RX FIFO on unrelated instructions.
    output wire         dmem_re,
    // one-cycle-early version: high during S_EXEC on the cycle the core is
    // ABOUT to move into S_MEM next cycle. A registered-read peripheral
    // (anything needing one cycle of latency after its own enable, like
    // sync_fifo's rd_en/rd_data) must pop on this signal, one cycle ahead
    // of dmem_re, so its output is already valid by the time dmem_re (and
    // the core's S_MEM read) actually happens. Combinational-read memories
    // (plain RAM) can ignore this and just use dmem_addr directly.
    output wire         dmem_re_early
);

  // ---- opcode encoding (must match docs/isa_spec.md) ----
  localparam OP_ADD = 3'b000,
             OP_SUB  = 3'b001,
             OP_AND  = 3'b010,
             OP_LDI  = 3'b011,
             OP_LD   = 3'b100,
             OP_ST   = 3'b101,
             OP_BEQ  = 3'b110,
             OP_JMP  = 3'b111;

  // ---- FSM states ----
  localparam S_FETCH   = 3'd0,
             S_DECODE   = 3'd1,
             S_EXEC     = 3'd2,
             S_MEM      = 3'd3,
             S_WB       = 3'd4;

  reg [2:0] state;
  reg [7:0] pc;
  reg [1:0] flags;        // {C, Z}
  wire z_flag = flags[0];
  // C is stored (so a future SBC/ADC-style opcode could use it) but this
  // ISA's only conditional branch, BEQ, reads Z only -- so C has no reader
  // yet. Keep it, but tell the linter that's intentional, not a mistake.
  // verilator lint_off UNUSEDSIGNAL
  wire c_flag = flags[1];
  // verilator lint_on UNUSEDSIGNAL

  // verilator lint_off UNUSEDSIGNAL
  reg [15:0] ir;          // latched instruction; low 2 bits are reserved/unused per the encoding
  // verilator lint_on UNUSEDSIGNAL
  wire [2:0] opcode  = ir[15:13];
  wire [2:0] f_rd    = ir[12:10];
  wire [2:0] f_rs2   = ir[9:7];
  wire [7:0] f_imm8  = ir[9:2];
  wire [7:0] f_target = ir[12:5];

  assign pmem_addr = pc;

  // ---- register file ----
  wire [7:0] rd_val, rs2_val;
  reg        rf_we;
  reg  [7:0] rf_wdata;

  regfile8 u_rf (
      .clk(clk), .rst_n(rst_n),
      .rd_sel(f_rd), .rs2_sel(f_rs2),
      .rd_data(rd_val), .rs2_data(rs2_val),
      .we(rf_we), .wr_data(rf_wdata)
  );

  // ---- ALU ----
  wire [7:0] alu_result;
  wire       alu_zero, alu_carry;
  alu8 u_alu (
      .op(opcode), .a(rd_val), .b(rs2_val),
      .result(alu_result), .zero(alu_zero), .carry(alu_carry)
  );

  // ---- data memory interface ----
  assign dmem_addr  = rs2_val;     // LD/ST address always comes from rs2's value
  assign dmem_wdata = rd_val;      // ST stores rd's value
  reg dmem_we_r;
  assign dmem_we = dmem_we_r;
  assign dmem_re = (state == S_MEM);
  assign dmem_re_early = (state == S_EXEC) && (opcode == OP_LD);

  // ---- main FSM ----
  always @(posedge clk) begin
    if (!rst_n) begin
      state    <= S_FETCH;
      pc       <= 8'd0;
      flags    <= 2'b00;
      ir       <= 16'd0;
      rf_we    <= 1'b0;
      dmem_we_r <= 1'b0;
      rf_wdata <= 8'd0;
    end else begin
      // defaults: pulse for exactly the cycle that needs them
      rf_we     <= 1'b0;
      dmem_we_r <= 1'b0;

      case (state)
        S_FETCH: begin
          ir    <= pmem_instr;
          state <= S_DECODE;
        end

        S_DECODE: begin
          // register reads are combinational off f_rd/f_rs2, already valid
          // this cycle since `ir` was latched last cycle. Nothing to do but
          // move on -- this state exists to keep each stage single-purpose
          // and easy to read on a waveform (documented simplicity, not an
          // artifact of needing an extra cycle).
          state <= S_EXEC;
        end

        S_EXEC: begin
          case (opcode)
            OP_ADD, OP_SUB, OP_AND: begin
              flags <= {alu_carry, alu_zero};
              state <= S_WB;
            end
            OP_LDI: begin
              state <= S_WB;
            end
            OP_LD: state <= S_MEM;
            OP_ST: begin
              dmem_we_r <= 1'b1;
              state     <= S_FETCH;
              pc        <= pc + 8'd1;
            end
            OP_BEQ: begin
              pc    <= z_flag ? f_target : (pc + 8'd1);
              state <= S_FETCH;
            end
            OP_JMP: begin
              pc    <= f_target;
              state <= S_FETCH;
            end
            default: state <= S_FETCH;
          endcase
        end

        S_MEM: begin
          // dmem_rdata is combinational off dmem_addr (=rs2_val), valid now
          state <= S_WB;
        end

        S_WB: begin
          rf_we <= 1'b1;
          case (opcode)
            OP_ADD, OP_SUB, OP_AND: rf_wdata <= alu_result;
            OP_LDI:                  rf_wdata <= f_imm8;
            OP_LD:                   rf_wdata <= dmem_rdata;
            default:                 rf_wdata <= 8'd0;
          endcase
          pc    <= pc + 8'd1;
          state <= S_FETCH;
        end

        default: state <= S_FETCH;
      endcase
    end
  end

endmodule

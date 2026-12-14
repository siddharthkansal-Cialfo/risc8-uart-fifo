# SPDX-License-Identifier: Apache-2.0
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
WAVES ?= 1

SRC_DIR := $(realpath ../src)

ifeq ($(MODULE),)
MODULE := test_risc8_top
endif

ifeq ($(MODULE),test_alu8)
    TOPLEVEL := alu8
    VERILOG_SOURCES := $(SRC_DIR)/alu8.v
else ifeq ($(MODULE),test_regfile8)
    TOPLEVEL := regfile8
    VERILOG_SOURCES := $(SRC_DIR)/regfile8.v
else ifeq ($(MODULE),test_sync_fifo)
    TOPLEVEL := sync_fifo
    VERILOG_SOURCES := $(SRC_DIR)/sync_fifo.v
else ifeq ($(MODULE),test_uart)
    TOPLEVEL := uart_top_tb_wrap
    VERILOG_SOURCES := $(SRC_DIR)/uart_tx.v $(SRC_DIR)/uart_rx.v $(SRC_DIR)/baud_gen.v uart_top_tb_wrap.v
else
    TOPLEVEL := risc8_top
    VERILOG_SOURCES := $(SRC_DIR)/alu8.v $(SRC_DIR)/regfile8.v $(SRC_DIR)/prog_mem.v \
                       $(SRC_DIR)/data_mem.v $(SRC_DIR)/risc8_core.v $(SRC_DIR)/sync_fifo.v \
                       $(SRC_DIR)/uart_tx.v $(SRC_DIR)/uart_rx.v $(SRC_DIR)/baud_gen.v \
                       $(SRC_DIR)/risc8_top.v
    # PROG_INIT_FILE must be an absolute path: prog_mem.v's $readmemh runs
    # relative to the simulator's working directory, which is sim_build/,
    # not test/ -- a relative "programs/uart_echo.hex" would silently fail
    # to find the file from there.
    COMPILE_ARGS += -Prisc8_top.PROG_INIT_FILE=\"$(PWD)/programs/uart_echo.hex\"
    COMPILE_ARGS += -Prisc8_top.BAUD_DIVISOR=4
endif

export PYTHONPATH := $(PWD):$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim

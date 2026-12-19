# Makefile
# See https://docs.cocotb.org/en/stable/quickstart.html for more info

# defaults
SIM ?= icarus
FST ?= -fst # Use more efficient FST format
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
TARGET ?= chip
ARBITRATION ?= 6
CHAINS ?= 1
BATCH_DEPTH ?= 4
PACKED_TASK_UPLOAD ?= 1
PROJECT_SOURCES = project_event.v event_control_system.v event_protocol_engine.v event_engine_slot.v event_channels.v event_recorder.v event_sram_256x16.v event_sram_bb.v event_scheduler.v forg_host_spi.v
TESTBENCH = tb_event.v
ifeq ($(GATES),yes)
COCOTB_TEST_MODULES ?= test_gate_smoke
COCOTB_TEST_FILTER ?= ^test_gate_smoke\.gate_
else
COCOTB_TEST_MODULES ?= test_event,test_timing_benchmark,test_chain_pins,test_batch_pins,test_overlap
endif
TOPLEVEL = tb

ifeq ($(TARGET),chip)
SRAM_MODEL = $(PWD)/sram_model/RM_IHPSG13_1P_256x16_c2_bm_bist.v $(PWD)/sram_model/RM_IHPSG13_1P_core_behavioral_bm_bist.v
VERILOG_SOURCES += $(SRAM_MODEL)
COMPILE_ARGS += -DSIM -DFUNCTIONAL
ifneq ($(GATES),yes)
COMPILE_ARGS += -Ptb.BATCH_DEPTH=$(BATCH_DEPTH) -Ptb.CHAINS=$(CHAINS) -Ptb.ARBITRATION=$(ARBITRATION) -Ptb.PACKED_TASK_UPLOAD=$(PACKED_TASK_UPLOAD)
endif
endif

ifeq ($(TARGET),policy)
PROJECT_SOURCES = event_scheduler.v
TESTBENCH =
COCOTB_TEST_MODULES = test_scheduler_policy
TOPLEVEL = event_scheduler
COMPILE_ARGS += -Pevent_scheduler.CHAINS=$(CHAINS) -Pevent_scheduler.ARBITRATION=$(ARBITRATION)
export ARBITRATION
ifeq ($(GATES),yes)
$(error TARGET=policy exercises the scheduler RTL)
endif
endif

ifeq ($(TARGET),mrg)
PROJECT_SOURCES = event_mrg.v event_control_system.v event_protocol_engine.v event_engine_slot.v event_channels.v event_recorder.v event_sram_256x16.v event_scheduler.v
TESTBENCH =
COCOTB_TEST_MODULES = test_event_mrg
TOPLEVEL = event_mrg
ifeq ($(GATES),yes)
$(error TARGET=mrg exercises the FPGA RTL)
endif
endif

ifneq ($(GATES),yes)

# RTL simulation:
SIM_BUILD = sim_build/$(TARGET)/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))

else

# Gate level simulation:
SIM_BUILD				= sim_build/gl
COMPILE_ARGS    += -DGL_TEST
VERILOG_SOURCES += $(PDK_ROOT)/ihp-sg13cmos5l/libs.ref/sg13cmos5l_io/verilog/sg13cmos5l_io.v
VERILOG_SOURCES += $(PDK_ROOT)/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog/sg13cmos5l_udp.v
VERILOG_SOURCES += $(PDK_ROOT)/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog/sg13cmos5l_stdcell.v

# this gets copied in by the GDS action workflow
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v

endif

# Allow sharing configuration between design and testbench via `include`:
COMPILE_ARGS 		+= -I$(SRC_DIR)

# Include the testbench sources:
VERILOG_SOURCES += $(addprefix $(PWD)/,$(TESTBENCH))

# List test modules to run, separated by commas and without the .py suffix:

# include cocotb's make rules to take care of the simulator setup
include $(shell cocotb-config --makefiles)/Makefile.sim

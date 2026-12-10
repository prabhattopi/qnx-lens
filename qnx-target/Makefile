QNX_CC = qcc
CFLAGS = -Vgcc_ntox86_64 -O2 -Wall -Wextra -std=gnu11
BIN_DIR = bin
BUILD_DIR = build
IFS_OUT = $(BUILD_DIR)/ifs-x86_64.bin

.PHONY: all clean dirs

all: dirs $(BIN_DIR)/qnx_lens_workload $(BIN_DIR)/b64_dump $(IFS_OUT)

dirs:
	mkdir -p $(BIN_DIR)

$(BIN_DIR)/qnx_lens_workload: src/qnx_lens_workload.c
	$(QNX_CC) $(CFLAGS) -o $@ $<

$(BIN_DIR)/b64_dump: src/b64_dump.c
	$(QNX_CC) $(CFLAGS) -o $@ $<

$(IFS_OUT): build/qnx-lens-x86_64.build $(BIN_DIR)/qnx_lens_workload $(BIN_DIR)/b64_dump scripts/run_capture.sh
	cd $(BUILD_DIR) && mkifs -v qnx-lens-x86_64.build ifs-x86_64.bin

clean:
	rm -rf $(BIN_DIR) $(IFS_OUT)

# SPDX-License-Identifier: Apache-2.0
ARCH ?= x86_64
# Target executables live on the build host, outside the checkout.
OUT ?= $(HOME)/.cache/hmi-playtest/$(shell pwd | cksum | cut -d' ' -f1)/$(ARCH)
CC := qcc -Vgcc_nto$(ARCH)
CFLAGS := -std=gnu11 -Wall -Wextra -Werror
PROBE := $(wildcard probe/core/*.c probe/qnx/*.c)
HEADERS := $(wildcard probe/core/*.h probe/qnx/*.h)
.PHONY: all aarch64 print-out

all: $(OUT)/playprobe $(OUT)/tapwin $(OUT)/pprelay

$(OUT)/playprobe: $(PROBE) $(HEADERS)
	mkdir -p $(OUT)
	$(CC) $(CFLAGS) $(PROBE) -lscreen -lsocket -o $@

$(OUT)/pprelay: probe/relay/relay.c probe/core/proto.c probe/core/proto.h
	mkdir -p $(OUT)
	$(CC) $(CFLAGS) probe/relay/relay.c probe/core/proto.c -lsocket -o $@

$(OUT)/tapwin: tests/target/tapwin.c
	mkdir -p $(OUT)
	$(CC) $(CFLAGS) $< -lscreen -o $@

aarch64:
	$(MAKE) ARCH=aarch64le all

print-out:
	@echo "$(OUT)"

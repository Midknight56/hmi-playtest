# SPDX-License-Identifier: Apache-2.0
ROOT := ../..
OUT := $(ROOT)/build/host
CORE := $(ROOT)/probe/core
CC := gcc
CFLAGS := -std=c11 -Wall -Wextra -Werror -pedantic
PYTHON ?= $(if $(wildcard $(ROOT)/build/venv/bin/python),$(ROOT)/build/venv/bin/python,python3)

.PHONY: test core
core:
	mkdir -p $(OUT)
	$(CC) $(CFLAGS) -I$(CORE) test_proto.c $(CORE)/proto.c -o $(OUT)/test_proto
	$(OUT)/test_proto $(OUT)/fixture.bin
	$(CC) $(CFLAGS) -I$(CORE) test_tiles.c $(CORE)/proto.c $(CORE)/tiles.c -o $(OUT)/test_tiles
	$(OUT)/test_tiles

test: core
	cd $(ROOT) && PYTHONDONTWRITEBYTECODE=1 $(abspath $(shell command -v $(PYTHON))) -m pytest -q tests/host

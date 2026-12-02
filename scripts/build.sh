#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")/.."
: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
make all
make -C tests/host core

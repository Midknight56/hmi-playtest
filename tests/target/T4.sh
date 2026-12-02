#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -eo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T4.sh <new machine name>}
source ~/qnx800/qnxsdp-env.sh
build_dir=$(mktemp -d)
started=0
cleanup() {
    if [[ $started == 1 ]]; then
        "$QVM" down "$name" >&2
    fi
    rm -f -- "$build_dir/facts_peer" "$build_dir/facts_app"
    rmdir -- "$build_dir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

for fixture in facts_peer facts_app; do
    qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror \
        "tests/target/facts/$fixture.c" -lslog2 -o "$build_dir/$fixture"
done
port=$(bash scripts/target-up.sh "$name")
started=1
"$QVM" put "$name" "$build_dir/facts_peer" "$build_dir/facts_app" /tmp
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -u tests/target/facts/check.py "$name" "$port"

#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T7.sh <fresh machine name>}

for ((attempt=1; ; ++attempt)); do
    if startup=$(bash scripts/target-up.sh "$name" 2>&1); then
        break
    fi
    if [[ $startup != *'limit reached'* || $attempt -ge 60 ]]; then
        printf '%s\n' "$startup" >&2
        exit 1
    fi
    sleep 15
done
trap '"$QVM" down "$name" >/dev/null' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
port=${startup##*$'\n'}

bash sample-app/install.sh "$name"
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
"${PYTHON:-python3}" -B tests/host/test_oracles.py "$name" "$port"

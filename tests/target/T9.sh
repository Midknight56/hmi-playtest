#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T9.sh <fresh machine name>}
python=build/venv/bin/python
model=${PLAYTEST_ADVISER_MODEL:-$("$python" -B -c 'from agent.ai import DEFAULT_MODEL; print(DEFAULT_MODEL)')}
model_port=${PLAYTEST_ADVISER_PORT:-11434}

"$python" -B -m unittest discover -s tests/host -p test_adviser.py
"$python" -B - "$model" "$model_port" <<'PY'
import json
import sys
from http.client import HTTPConnection

model, port = sys.argv[1:]
with_port = HTTPConnection("127.0.0.1", int(port), timeout=5)
try:
    with_port.request("GET", "/api/tags")
    reply = with_port.getresponse()
    installed = json.load(reply)
finally:
    with_port.close()
if reply.status != 200 or model not in {row["name"] for row in installed["models"]}:
    sys.exit(f"Start the local model server with {model} installed before T9.")
print(f"PASS local model installed on port {port}")
PY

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
"$python" -B sample-app/check_switches.py "$name" "$port" --deep-freeze
"$python" -B tests/target/explorewin/score.py "$name" "$port" --model "$model" --model-port "$model_port"

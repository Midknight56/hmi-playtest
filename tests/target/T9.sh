#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T9.sh <fresh machine name>}
model=${PLAYTEST_ADVISER_MODEL:-huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M}
model_port=${PLAYTEST_ADVISER_PORT:-11434}

python3 -B -m unittest discover -s tests/host -p test_adviser.py
python3 - "$model" "$model_port" <<'PY'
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
trap 'qvm down "$name" >/dev/null' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
port=${startup##*$'\n'}

bash sample-app/install.sh "$name"
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
python3 -B sample-app/check_switches.py "$name" "$port" --deep-freeze
python3 -B tests/host/test_adviser.py "$name" "$port" "$model" "$model_port"

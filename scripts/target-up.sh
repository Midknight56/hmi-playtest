#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Start a fresh named machine. On success stdout contains only its host port.
set -eu
cd "$(dirname "$0")/.."
name=${1:?usage: target-up.sh <new machine name>}
out=$(make -s print-out)
[[ -x $out/playprobe && -x $out/tapwin ]] || { echo 'Run scripts/build.sh first' >&2; exit 1; }
cleanup() { qvm down "$name" >/dev/null; }
# Only stop a partial start when this invocation actually started the guest.
if ! boot=$(qvm up "$name" 2>&1); then
    [[ $boot != *"$name did not answer ssh"* ]] || cleanup
    printf '%s\n' "$boot" >&2
    exit 1
fi
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
qvm screen "$name" >&2
qvm put "$name" "$out/playprobe" "$out/tapwin" /tmp
qvm sudo "$name" 'chmod 755 /tmp/playprobe /tmp/tapwin && /tmp/playprobe </dev/null >/tmp/playprobe.log 2>&1 &'
port=$(qvm info "$name" | tr ' ' '\n' | sed -n 's/^port8000=//p')
for ((i=0; i<40; ++i)); do
    if PYTHONDONTWRITEBYTECODE=1 python3 - "$port" <<'PY'
import sys
from agent.probe_client import ProbeClient
try:
    with ProbeClient("127.0.0.1", int(sys.argv[1]), timeout=1) as client:
        client.hello()
except (OSError, ValueError):
    sys.exit(1)
PY
    then
        trap - EXIT
        echo "$port"
        exit 0
    fi
    sleep 0.25
done
qvm sudo "$name" 'cat /tmp/playprobe.log' >&2
exit 1

#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Start a fresh named machine. On success stdout contains only its host port.
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools/qvm}
set -eu
cd "$(dirname "$0")/.."
name=${1:?usage: target-up.sh <new machine name>}
out=$(make -s print-out)
[[ -x $out/playprobe && -x $out/tapwin ]] || { echo 'Run scripts/build.sh first' >&2; exit 1; }
cleanup() { "$QVM" down "$name" >/dev/null; }
# Only stop a partial start when this invocation actually started the guest.
if ! boot=$("$QVM" up "$name" 2>&1); then
    [[ $boot != *"$name did not answer ssh"* ]] || cleanup
    printf '%s\n' "$boot" >&2
    exit 1
fi
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
"$QVM" screen "$name" >&2
"$QVM" put "$name" "$out/playprobe" "$out/tapwin" /tmp
# The stock image assigns the probe port to its development connector.
# Release it only on the disposable guest created above. SSH stays available.
"$QVM" sudo "$name" 'slmctl -n /dev/slm-init "stop qconn" && { slay -f -s KILL qconn 2>/dev/null || true; }' >&2
for ((i=0; i<20; ++i)); do
    sockets=$("$QVM" sudo "$name" 'sockstat -4 -l -P tcp')
    if ! grep -Eq ':8000[[:space:]]' <<<"$sockets"; then break; fi
    sleep 0.25
done
if grep -Eq ':8000[[:space:]]' <<<"$sockets"; then
    echo "Guest port 8000 is still occupied" >&2
    exit 1
fi
# The probe runs as user and group 89. Restart the system logger with a read only grant for
# group 89 on every log buffer (slogger2 -g), as a device image would in its start script.
"$QVM" sudo "$name" 'slay -f slogger2; slogger2 -U 21:21 -g 89 </dev/null >/dev/null 2>&1 & sleep 1; pidin -p slogger2 arg | grep -q -- "-g 89"' >&2
"$QVM" sudo "$name" 'chmod 755 /tmp/playprobe /tmp/tapwin || exit 1; /tmp/playprobe </dev/null >/tmp/playprobe.log 2>&1 &'
port=$("$QVM" info "$name" | tr ' ' '\n' | sed -n 's/^port8000=//p')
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
"$QVM" sudo "$name" 'cat /tmp/playprobe.log' >&2
exit 1

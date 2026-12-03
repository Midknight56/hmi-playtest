#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Start a fresh named machine. On success stdout contains only its host port.
# The host reaches the probe through the relay (pprelay), which passes every request
# through /dev/playprobe. PLAYPROBE_PATH=socket starts the older direct probe socket.
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools/qvm}
set -eu
cd "$(dirname "$0")/.."
name=${1:?usage: target-up.sh <new machine name>}
out=$(make -s print-out)
[[ -x $out/playprobe && -x $out/tapwin && -x $out/pprelay ]] || { echo 'Run scripts/build.sh first' >&2; exit 1; }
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
"$QVM" put "$name" "$out/playprobe" "$out/tapwin" "$out/pprelay" /tmp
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
case ${PLAYPROBE_PATH:-relay} in
relay)
    "$QVM" sudo "$name" 'chmod 755 /tmp/playprobe /tmp/tapwin /tmp/pprelay || exit 1
/tmp/playprobe </dev/null >/tmp/playprobe.log 2>&1 &
waitfor /dev/playprobe 10 || { cat /tmp/playprobe.log; exit 1; }
/tmp/pprelay </dev/null >/tmp/pprelay.log 2>&1 &' >&2
    ;;
socket)
    "$QVM" sudo "$name" 'chmod 755 /tmp/playprobe /tmp/tapwin || exit 1; /tmp/playprobe --socket </dev/null >/tmp/playprobe.log 2>&1 &'
    ;;
*) echo "PLAYPROBE_PATH must be relay or socket" >&2; exit 2 ;;
esac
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
"$QVM" sudo "$name" 'cat /tmp/playprobe.log; cat /tmp/pprelay.log 2>/dev/null' >&2
exit 1

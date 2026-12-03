#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# The host's main path goes through /dev/playprobe. Fails if anything else answers the host:
# the probe must hold no network port, the relay must be the only listener on port 8000,
# the host's requests must show in the relay's own count, and with the relay stopped the
# host must get no answer at all.
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T12.sh <fresh machine name>}

for ((attempt=1; ; ++attempt)); do
    if port=$(bash scripts/target-up.sh "$name" 2>"/tmp/T12.$$.err"); then
        break
    fi
    if ! grep -q 'limit reached' "/tmp/T12.$$.err" || (( attempt >= 60 )); then
        cat "/tmp/T12.$$.err" >&2
        rm -f "/tmp/T12.$$.err"
        exit 1
    fi
    sleep 15
done
rm -f "/tmp/T12.$$.err"
trap '"$QVM" down "$name" >/dev/null' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
fail() { printf 'FAIL T12: %s\n' "$*" >&2; exit 1; }

listeners=$("$QVM" sudo "$name" 'sockstat -4 -l -P tcp' | tr -d '\r')
grep -Eq '^[^ ]+ +pprelay +[0-9]+ .*:8000[[:space:]]' <<<"$listeners" ||
    fail "the relay does not hold port 8000"$'\n'"$listeners"
if grep -Eq ' playprobe ' <<<"$listeners"; then
    fail "the probe holds a network port"$'\n'"$listeners"
fi
echo 'PASS T12: port 8000 belongs to the relay and the probe holds no network port'

relay=$("$QVM" sudo "$name" 'pidin -p pprelay -F "%a %U %V"' | tr -d '\r')
pid=$(awk '$1 ~ /^[0-9]+$/ && $2 == 21 && $3 == 21 { print $1 }' <<<"$relay")
[[ $pid =~ ^[0-9]+$ ]] || fail "the relay does not run as user 21"$'\n'"$relay"
abilities=$("$QVM" sudo "$name" "pidin -p $pid abilities" | tr -d '\r')
awk '$1 == "eol" && $2 ~ /^[RD-]-L[I-]$/ { ok = 1 } END { exit !ok }' <<<"$abilities" ||
    fail "the relay's abilities are not locked"$'\n'"$abilities"
echo 'PASS T12: the relay runs as user 21 with its abilities locked'

before=$("$QVM" sudo "$name" 'cat /tmp/pprelay.log' | tr -d '\r' |
         sed -n 's/^pprelay: \([0-9]*\) requests passed.*/\1/p' | tail -1)
before=${before:-0}
PYTHONDONTWRITEBYTECODE=1 python3 - "$port" <<'PY' || fail 'the host could not use the probe through the relay'
import sys
from agent.probe_client import ProbeClient
with ProbeClient("127.0.0.1", int(sys.argv[1]), timeout=10) as client:
    client.hello()
    frame = client.get_frame(0)
    client.facts()
    assert frame.width > 0 and frame.height > 0
PY
after=
for ((i=0; i<20; ++i)); do
    after=$("$QVM" sudo "$name" 'cat /tmp/pprelay.log' | tr -d '\r' |
            sed -n 's/^pprelay: \([0-9]*\) requests passed.*/\1/p' | tail -1)
    [[ -n $after ]] && (( after >= before + 3 )) && break
    sleep 0.25
done
[[ -n $after ]] && (( after >= before + 3 )) ||
    fail "the relay's own count did not rise by 3 (before ${before}, after ${after:-none})"
echo "PASS T12: the host's 3 requests passed through /dev/playprobe (relay count ${before} to ${after})"

"$QVM" sudo "$name" "kill $pid" >/dev/null
for ((i=0; i<20; ++i)); do
    "$QVM" sudo "$name" "pidin -p $pid -F %a" | tr -d '\r' | grep -qx "$pid" || break
    sleep 0.25
done
if PYTHONDONTWRITEBYTECODE=1 python3 - "$port" <<'PY'
import sys
from agent.probe_client import ProbeClient
try:
    with ProbeClient("127.0.0.1", int(sys.argv[1]), timeout=3) as client:
        client.hello()
except (OSError, ValueError):
    sys.exit(1)
PY
then
    fail 'the host still got an answer with the relay stopped'
fi
echo 'PASS T12: with the relay stopped the host gets no answer, so no other path exists'

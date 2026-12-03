#!/usr/bin/env bash
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)/tools/qvm}
set -euo pipefail

cd "$(dirname "$0")/../../.."
output=$1
mode=${2:-auto}
machine=hmi-playtest-g1
probe=tests/firstchecks/C1
mkdir -p "$output"

for source in win inject; do
    if [[ ! -f "$probe/$source.c" ]]; then
        echo "FAIL: missing $probe/$source.c"
        exit 1
    fi
done

source ~/qnx800/qnxsdp-env.sh >/dev/null
for source in win inject; do
    qcc -Vgcc_ntox86_64 -Wall -Wextra -Werror "$probe/$source.c" \
        -o "$output/c1-$source" -lscreen
done

trap '"$QVM" down "$machine" >"$output/down.log"' EXIT
"$QVM" up "$machine" >"$output/up.log"
"$QVM" screen "$machine" >"$output/screen.log"
"$QVM" ssh "$machine" 'id; ls -l /dev/screen/.provider /dev/screen/.inject; true' >"$output/access.log" 2>&1
"$QVM" put "$machine" "$output/c1-win" "$output/c1-inject" /tmp
"$QVM" ssh "$machine" '/tmp/c1-win </dev/null >/tmp/c1-win.log 2>&1 &'
for attempt in {1..20}; do
    "$QVM" ssh "$machine" 'cat /tmp/c1-win.log' >"$output/window.log"
    if grep -q '^READY 1280 768$' "$output/window.log"; then
        break
    fi
    sleep 0.25
done
grep -q '^READY 1280 768$' "$output/window.log" || {
    cat "$output/window.log"
    echo 'FAIL: no full screen window'
    exit 1
}

points=(48 40 640 40 1224 40 48 384 640 384 1224 384 48 704 640 704 1224 704 972 525)
status=0
case "$mode" in
    auto|provider|app)
        "$QVM" ssh "$machine" /tmp/c1-inject "${mode/auto/provider}" "${points[@]}" \
            >"$output/inject.log" 2>&1 || status=$?
        if [[ $mode == auto && $status != 0 ]] &&
            grep -Eq '^screen_create_context.*: errno (1|13) ' "$output/inject.log"; then
            mv "$output/inject.log" "$output/inject-user.log"
            cat "$output/inject-user.log"
            echo 'Retrying the provider context as root'
            status=0
            "$QVM" sudo "$machine" /tmp/c1-inject provider "${points[@]}" \
                >"$output/inject.log" 2>&1 || status=$?
        fi
        ;;
    root-provider)
        "$QVM" sudo "$machine" /tmp/c1-inject provider "${points[@]}" \
            >"$output/inject.log" 2>&1 || status=$?
        ;;
    *) echo "FAIL: unknown mode $mode"; exit 1 ;;
esac
sleep 0.25
"$QVM" get "$machine" /tmp/c1-win.log "$output"
cat "$output/inject.log"
"$QVM" shot "$machine" "$output/C1.png"
if (( status != 0 )); then
    exit "$status"
fi

python3 - "$output/c1-win.log" "${points[@]}" <<'PY'
import sys
from pathlib import Path

log = Path(sys.argv[1]).read_text().splitlines()
positions = iter(map(int, sys.argv[2:]))
points = list(zip(positions, positions))
expected = []
for x, y in points:
    expected.extend([
        ("down", 0, x, y, 0, -1),
        ("move", 0, x + 7, y + 5, 0, -1),
        ("up", 0, x + 7, y + 5, 0, -1),
    ])
expected.extend([
    ("pointer", -1, 640, 384, 1, -1),
    ("pointer", -1, 640, 384, 0, -1),
    ("key-down", -1, -1, -1, -1, 97),
    ("key-up", -1, -1, -1, -1, 97),
])

received = []
for line in log:
    if line.startswith("INPUT "):
        _, kind, *fields = line.split()
        received.append((kind, *map(int, fields)))

if len(received) != len(expected):
    sys.exit(f"FAIL: expected {len(expected)} input events, received {len(received)}")

max_delta = 0
for want, got in zip(expected, received):
    delta = max(abs(want[2] - got[2]), abs(want[3] - got[3]))
    if want[:2] != got[:2] or want[4:] != got[4:] or delta > 1:
        sys.exit(f"FAIL: expected {want}, received {got}")
    max_delta = max(max_delta, delta)

print(f"PASS: {len(points)} points, {3 * len(points)} touch events, "
      f"2 pointer events, 2 key events, max error {max_delta} px")
PY

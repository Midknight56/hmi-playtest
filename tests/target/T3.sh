#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T3.sh <new machine name> [wait|status]}
# Use status to check this piece before the frame service implements waiting.
mode=${2:-wait}
[[ $mode == wait || $mode == status ]] || exit 2
tmp=$(mktemp -d)
started=0
cleanup() {
    if ((started)); then "$QVM" down "$name" >/dev/null || return; fi
    rm -f "$tmp/devicecheck"
    rmdir "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -DTAPWIN_DEVICE_TEST \
    tests/target/tapwin.c probe/core/proto.c -o "$tmp/devicecheck"
port=$(scripts/target-up.sh "$name")
started=1
"$QVM" put "$name" "$tmp/devicecheck" /tmp
"$QVM" ssh "$name" 'chmod 755 /tmp/devicecheck || exit 1; /tmp/tapwin extended >/tmp/tapwin.t3 2>&1 </dev/null &'
input_status=0
python3 - "$name" "$port" <<'PY' || input_status=$?
import subprocess
import sys
import time

from agent.probe_client import Action, InputKind, ProbeClient, ProbeError

name, port = sys.argv[1:]


def events():
    return subprocess.check_output(
        ["qvm", "ssh", name, "cat /tmp/tapwin.t3"], text=True
    ).splitlines()


def wait_for(check):
    for _ in range(30):
        lines = events()
        if check(lines):
            return lines
        time.sleep(0.1)
    raise SystemExit(f"FAIL: missing window events, last lines {lines[-8:]}")


def check_points(observed, expected):
    assert len(observed) == len(expected), (len(observed), len(expected))
    worst = 0
    for line, (kind, x, y, *extra) in zip(observed, expected):
        tag, px, py, *values = line.split()
        assert tag == kind and list(map(int, values)) == extra, (line, kind, extra)
        error = max(abs(int(px) - x), abs(int(py) - y))
        assert error <= 1, (line, kind, x, y)
        worst = max(worst, error)
    return worst


lines = wait_for(lambda lines: any(line.startswith("READY ") for line in lines))
ready = next(line for line in lines if line.startswith("READY "))
width, height = map(int, ready.split()[1:])
assert width >= 80 and height >= 96, ready
with ProbeClient("127.0.0.1", int(port)) as client:
    client.hello()
    expected = []
    for i in range(1000):
        x, y = 8 + (i * 37) % (width - 16), 8 + (i * 53) % (height - 16)
        for kind in (InputKind.DOWN, InputKind.UP):
            client.inject(Action(kind, x, y))
            expected.append((kind.name, x, y))
    lines = wait_for(lambda lines: sum(line.startswith("UP ") for line in lines) >= 1000)
    touch = [line for line in lines if line.startswith(("DOWN ", "MOVE ", "UP "))]
    worst = check_points(touch, expected)
    print(f"PASS 1000 tap pairs, max error {worst} px", flush=True)
    move = [(InputKind.DOWN, 20, 33), (InputKind.MOVE, 43, 56), (InputKind.UP, 43, 56)]
    pointer = [(width // 2, height // 2), (width // 3, height // 3),
               (width // 4, height // 5)]
    try:
        for kind, x, y in move:
            client.inject(Action(kind, x, y))
        for x, y in pointer:
            for buttons in (1, 0):
                client.inject(Action(InputKind.POINTER, x, y, value=buttons))
        for pressed in (1, 0):
            client.inject(Action(InputKind.KEY, value=ord("a"), flags=pressed))
    except ProbeError as error:
        raise SystemExit(f"FAIL: input request returned {error.code} ({error})")
    lines = wait_for(lambda lines: "KEY 97 0" in lines)
    touch = [line for line in lines if line.startswith(("DOWN ", "MOVE ", "UP "))]
    check_points(touch, expected + [(kind.name, x, y) for kind, x, y in move])
    clicks = [line for line in lines if line.startswith("POINTER ")]
    check_points(clicks, [("POINTER", x, y, buttons) for x, y in pointer for buttons in (1, 0)])
    assert [line for line in lines if line.startswith("KEY ")] == ["KEY 97 1", "KEY 97 0"]
    print("PASS touch move, three pointer clicks and key press and release")
PY
device_status=0
"$QVM" sudo "$name" "/tmp/devicecheck $mode" || device_status=$?
((input_status == 0 && device_status == 0))

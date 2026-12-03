#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
cd "$(dirname "$0")/.." || exit 1
source scripts/lib/gate-lib.sh
gaming_check=${PLAYTEST_GAMING_CHECK:-}
if [[ -z $gaming_check ]]; then
    for parent in ../.. ../../..; do
        if [[ -f $parent/qnx-hackathon/tools/is-gaming.ps1 ]]; then
            gaming_check=$(realpath "$parent/qnx-hackathon/tools/is-gaming.ps1")
            break
        fi
    done
fi
# The development PC has a check that holds the gate while its owner plays a game.
# Other machines do not have it, and run the gate without it.
if [[ -n $gaming_check && -f $gaming_check ]]; then
    if ! gaming_path=$(wslpath -w "$gaming_check"); then
        echo 'Gate stopped: game check unavailable' >&2
        exit 2
    fi
    if ! gaming=$(powershell.exe -NoProfile -NonInteractive -File "$gaming_path" 2>&1); then
        printf 'Gate stopped: %s\n' "${gaming%$'\r'}" >&2
        exit 2
    fi
    if [[ ${gaming%$'\r'} != free ]]; then
        echo 'Gate stopped: game check gave no clear result' >&2
        exit 2
    fi
fi
gate_begin "HMI Playtest Agent"
python=${PYTHON:-python3}
if [[ -z ${PYTHON:-} && -x build/venv/bin/python ]]; then python=build/venv/bin/python; fi
case $python in */*) python="$(cd "$(dirname "$python")" && pwd)/$(basename "$python")" ;; esac
export PYTHON=$python
if [[ $python == */build/venv/bin/python ]]; then
    # Editable, so the pytest plugin that generated tests use is always this checkout's code.
    "$python" -m pip install -q -e ".[test]" || { echo 'Gate stopped: Python requirements did not install' >&2; exit 2; }
fi
gate_case F5 "One frame and one tap" env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. \
    "$python" tests/target/test_skeleton.py "${1:-playtest-$$}" --out build/skeleton
gate_case T1 "Host protocol and client" make -s -C tests/host test
planned_case() {
    local runner="tests/target/$1.sh"
    if [[ -f $runner ]]; then
        gate_case "$1" "$2" bash "$runner" "${machine}"
    else
        gate_todo "$1" "$2"
    fi
}
machine=${1:-playtest-$$}
planned_case T2 "Reference pixels and changed tiles"
planned_case T3 "1000 taps within one pixel"
planned_case T4 "Planted freeze and crash"
planned_case T5 "Clean cockpit tour"
planned_case T6 "Every cockpit screen reached"
planned_case T7 "Each planted bug on and off"
planned_case T8 "Generated tests reproduce and clear"
planned_case T10 "One command: clean app empty, planted freeze found"
planned_case T11 "Probe runs as an ordinary user with a locked list of abilities"
planned_case T12 "Host requests pass only through /dev/playprobe"
# Retain the shared result rows without reporting guest or boot times.
mkdir -p evidence
{
    echo '| Test | Checks | Result | Receipt |'
    echo '| --- | --- | --- | --- |'
    printf '%s\n' "${GATE_ROWS[@]}" | sed -E 's/\|[^|]*\|$/|/;s/\| PASS \|/| GREEN |/'
    echo
    echo "Red: $GATE_RED of ${#GATE_ROWS[@]}."
} | tee "evidence/gate-$(date +%Y%m%d-%H%M%S).md"
(( GATE_RED == 0 ))

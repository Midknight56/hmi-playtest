#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T5.sh <fresh machine name>}
shift
test=sample-app/tour.py
if [[ ${1:-} == --switches ]]; then
    test=sample-app/check_switches.py
    shift
fi

for ((attempt=1; ; ++attempt)); do
    if start=$(scripts/target-up.sh "$name" 2>&1); then
        break
    fi
    if [[ $start != *'limit reached'* || $attempt -ge 60 ]]; then
        printf '%s\n' "$start" >&2
        exit 1
    fi
    sleep 15
done
trap '"$QVM" down "$name" >/dev/null' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
port=${start##*$'\n'}

if [[ ! -f sample-app/install.sh ]]; then
    echo 'FAIL T5: sample-app/install.sh is missing' >&2
    exit 1
fi
bash sample-app/install.sh "$name"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
python=${PYTHON:-python3}
if [[ -z ${PYTHON:-} && -x build/venv/bin/python ]]; then python=build/venv/bin/python; fi
"$python" "$test" "$name" "$port" "$@"

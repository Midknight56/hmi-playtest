#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T8.sh <fresh machine name> [--test <file> [--bugs <list>]]}
shift
python=${PYTHON:-build/venv/bin/python}
[[ -x $python ]] || { echo 'Install the test requirements in build/venv first' >&2; exit 1; }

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
export PYTHONPATH="$PWD:$PWD/tests/host${PYTHONPATH:+:$PYTHONPATH}"
"$python" -B -m test_replay "$name" "$port" "$@"

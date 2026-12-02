#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T10.sh <fresh machine name>}
python=${PYTHON:-build/venv/bin/python}
[[ -x $python ]] || { echo 'Install the test requirements in build/venv first' >&2; exit 1; }
reports=build/T10/"$name"
mkdir -p "$reports"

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

run_case() {
    local label=$1 expected=$2 command_text status=0
    shift 2
    local reset=(bash sample-app/reset.sh "$name" "$@")
    printf -v command_text '%q ' "${reset[@]}"
    "${reset[@]}" >/dev/null
    "$python" -B -m agent run --machine "$name" --port "$port" --app cockpit \
        --budget 60 --restart "$command_text" --out "$reports/$label" || status=$?
    if [[ $status != "$expected" ]]; then
        echo "T10 $label: expected exit $expected, got $status" >&2
        return 1
    fi
    printf 'PASS T10 %s: exit %s\n' "$label" "$status"
}

run_case clean 0
grep -q '0 confirmed' "$reports/clean/index.html"
if grep -q '<article class="finding"' "$reports/clean/index.html"; then
    echo 'T10 clean: unexpected finding in report' >&2
    exit 1
fi
run_case freeze 1 --bugs freeze
grep -q '1 confirmed' "$reports/freeze/index.html"
grep -q '<article class="finding" data-kind="freeze"' "$reports/freeze/index.html"
grep -q 'Defrost froze the screen' "$reports/freeze/index.html"
grep -q 'mediasvc' "$reports/freeze/index.html"
test -s "$reports/freeze/assets/1/clip/observed.png"
test -s "$reports/freeze/assets/1/test/test_replay.py"
printf 'PASS T10: clean report is empty and freeze report identifies Defrost\n'

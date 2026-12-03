#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run every command of the codelab, in order, from a fresh clone of this repo, and check what it prints.
# Usage: codelab/check.sh <new machine name>     (needs QVM_IMG and the QNX SDP at ~/qnx800)
set -uo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
guide=$repo/codelab/markdown/find-hmi-bugs-without-test-scripts/find-hmi-bugs-without-test-scripts.md
name=${1:?usage: codelab/check.sh <new machine name>}
: "${QVM_IMG:?Set QVM_IMG to the quick start output folder}"
work=$(mktemp -d /tmp/hmi-codelab.XXXXXXXX)
log=$work/run.log
# The commands exactly as the guide shows them. The package install line is skipped (it needs sudo),
# the clone uses this checkout, the image path and the machine name come from the caller.
awk '/^```bash$/ {on=1; next} /^```$/ {on=0} on' "$guide" \
    | grep -v '^sudo apt install' \
    | sed -e "s|^git clone [^ ]* hmi-playtest$|git clone -q '$repo' hmi-playtest|" \
          -e "s|export QVM_IMG=/path/to/quickstart/output|export QVM_IMG='$QVM_IMG'|" \
          -e "s|lab-1|$name|g" > "$work/steps.sh"
grep -q "^git clone -q '$repo' hmi-playtest$" "$work/steps.sh" \
    || { echo "FAIL codelab: the guide's clone line was not found"; exit 1; }
# A clone must never wait for a password.
(cd "$work" && GIT_TERMINAL_PROMPT=0 bash "$work/steps.sh") >"$log" 2>&1
"$work/hmi-playtest/tools/qvm" down "$name" >/dev/null 2>&1 || true
expect=('passed' '0 findings' 'exit code 0' '1 finding' 'exit code 1'
        '1 failed' '1 passed')
missing=0 at=0
for text in "${expect[@]}"; do
    line=$(tail -n +"$((at + 1))" "$log" | grep -n -F -m1 -- "$text" | cut -d: -f1)
    if [[ -z $line ]]; then echo "FAIL codelab: '$text' not printed in order (log: $log)"; missing=1; break; fi
    at=$((at + line))
done
grep -q 'Defrost froze the screen' "$work/hmi-playtest/build/lab/freeze/index.html" 2>/dev/null \
    || { echo "FAIL codelab: freeze report does not name Defrost"; missing=1; }
if ((missing)); then exit 1; fi
echo "PASS codelab: every command ran from a fresh clone; clean 0 findings, freeze found, test fails then passes"

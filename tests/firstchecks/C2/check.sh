#!/usr/bin/env bash
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)/tools/qvm}
set -euo pipefail

vm=${1:-hmi-playtest-g2}
remote=/tmp/c2

if ! "$QVM" ssh "$vm" "test -x $remote/plain"; then
    echo 'FAIL: the plain probe is missing from the guest'
    exit 1
fi

"$QVM" ssh "$vm" "cd $remote && ./plain --check" | tr -d '\r' |
    awk '
        /^READY plain$/ { ready = 1 }
        /^WIDGET label 48 48 544 44 Flight controls$/ { label = 1 }
        /^WIDGET button 48 112 544 52 Arm$/ { arm = 1 }
        /^WIDGET button 48 180 544 52 Hold$/ { hold = 1 }
        /^WIDGET button 48 248 544 52 Reset$/ { reset = 1 }
        { print }
        END {
            if (!(ready && label && arm && hold && reset)) {
                print "FAIL: expected a posted frame and four widget records"
                exit 1
            }
            print "PASS: posted frame and four widget records"
        }'

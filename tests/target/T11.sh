#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T11.sh <fresh machine name>}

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

users=$("$QVM" sudo "$name" 'pidin -p playprobe -F "%a %U %V %W %X %Y %Z"')
if ! pid=$(awk '
    $1 ~ /^[0-9]+$/ {
        if (NF != 7 || $2 != 21 || $3 != 21 || $4 != 21 ||
            $5 != 21 || $6 != 21 || $7 != 21) wrong = 1
        if (pid && pid != $1) wrong = 1
        pid = $1
    }
    END { if (!pid || wrong) exit 1; print pid }
' <<<"$users"); then
    printf 'T11 expected probe user and group IDs of 21\n%s\n' "$users" >&2
    exit 1
fi
echo 'PASS T11: probe runs with user and group IDs of 21 (the system logger account)'

# A dash in the second flag position means the ordinary user cannot use it.
# L in the third position means the setting is locked.
abilities=$("$QVM" sudo "$name" "pidin -p $pid abilities")
if ! awk '
    BEGIN {
        required["xprocess_query"] = 1
        required["prot_exec"] = 1
        required["map_fixed"] = 1
    }
    $1 == "spawn_setuid" && $2 ~ /^[R-]-L[I-]$/ { denied = 1 }
    $1 == "eol" && $2 ~ /^[RD-]-L[I-]$/ { locked = 1 }
    $2 ~ /^[R-]N[L-][I-]$/ {
        if (!($1 in required) || substr($2, 3, 1) != "L") extra = 1
        delete required[$1]
    }
    END {
        for (name in required) missing = 1
        exit !(denied && locked && !extra && !missing)
    }
' <<<"$abilities"; then
    printf 'T11 expected only the locked probe abilities\n%s\n' "$abilities" >&2
    exit 1
fi
echo 'PASS T11: probe is denied the ability to start a process as another user'

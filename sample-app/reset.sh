#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools/qvm}
set -euo pipefail
name=${1:?usage: reset.sh <machine name> [--truth] [--bugs list]}
shift
args=()
while (($#)); do
    case $1 in
        --truth) args+=(--truth); shift ;;
        --bugs)
            if [[ ! ${2:-} =~ ^[a-z_]+(,[a-z_]+)*$ ]]; then
                echo 'Use a comma separated list of switch names' >&2
                exit 2
            fi
            args+=(--bugs "$2")
            shift 2
            ;;
        *) echo "Unknown reset option: $1" >&2; exit 2 ;;
    esac
done
"$QVM" ssh "$name" 'cd /tmp/cockpit && sh ./launch.sh' "${args[@]}"

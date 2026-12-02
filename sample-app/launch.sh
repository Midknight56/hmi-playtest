#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -e

is_cockpit() {
    pidin -p "$1" arguments 2>/dev/null | grep -Eq '(^|[[:space:]])(/tmp/cockpit/|\./)cockpit([[:space:]]|$)'
}

stop_cockpit() {
    [ -f "$1" ] || return 0
    read -r pid < "$1"
    case "$pid" in ''|*[!0-9]*) echo "Invalid cockpit process file: $1" >&2; return 1 ;; esac
    if is_cockpit "$pid"; then
        kill -KILL "$pid" 2>/dev/null || true
        tries=0
        while is_cockpit "$pid"; do
            tries=$((tries + 1))
            [ "$tries" -lt 40 ] || { echo "Cockpit process is still present" >&2; return 1; }
            sleep 0.1
        done
    fi
}

stop_cockpit cockpit.pid
stop_cockpit peer.pid
rm -f cockpit.pid peer.pid truth.json ready

export GSK_RENDERER=cairo
./cockpit "$@" </dev/null >cockpit.log 2>&1 &
pid=$!
printf '%s\n' "$pid" >cockpit.pid
tries=0
while [ ! -f ready ]; do
    tries=$((tries + 1))
    if ! kill -0 "$pid" 2>/dev/null || [ "$tries" -ge 100 ]; then
        cat cockpit.log >&2
        echo 'Cockpit did not paint its first view' >&2
        exit 1
    fi
    sleep 0.1
done
printf '%s\n' "$pid"

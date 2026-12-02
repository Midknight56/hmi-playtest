#!/usr/bin/env bash
set -euo pipefail

vm=$1
app=$2
shot=$3
case "$app" in qt|gtk|plain) ;; *) exit 2 ;; esac
remote=/tmp/c2
remote_log="$remote/$app.log"

qvm ssh "$vm" "cd $remote && rm -f $app.pid $app.log && { sh run-guest.sh $app </dev/null >/dev/null 2>&1 & }"
cleanup() {
    qvm ssh "$vm" "cd $remote && read pid < $app.pid && kill \"\$pid\" 2>/dev/null" || true
}
trap cleanup EXIT

for _ in {1..20}; do
    if qvm ssh "$vm" "grep -qx 'READY $app' $remote_log" 2>/dev/null; then
        qvm ssh "$vm" "cat $remote_log; grep '^as_stats.rss=' /proc/\$(cat $remote/$app.pid)/vmstat"
        qvm shot "$vm" "$shot"
        exit
    fi
    if qvm ssh "$vm" "cd $remote && read pid < $app.pid && ! kill -0 \"\$pid\" 2>/dev/null" 2>/dev/null; then
        break
    fi
    sleep 0.25
done

qvm ssh "$vm" "cat $remote_log" || true
echo "No READY marker for $app" >&2
exit 1

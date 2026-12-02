#!/bin/sh
set -e

await_server()
{
    attempt=0
    until grep -qx "$1" server.log; do
        attempt=$((attempt + 1))
        if [ "$attempt" -ge 10 ]; then
            cat server.log
            exit 1
        fi
        sleep 1
    done
}

./server >server.log 2>&1 &
server=$!
trap 'kill "$server" ${client:-} 2>/dev/null || true' EXIT
await_server ready
./client &
client=$!
await_server received

echo "server=$server client=$client"
echo "Unprivileged probe of root client"
sudo -n -u qnxuser ./probe "$client" 2>&1 || echo "probe exit=$?"
echo "Root probe"
./probe "$client"
echo "Root pidin"
pidin -p "$client"

#!/usr/bin/env bash
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)/tools/qvm}
set -eo pipefail

source_dir=$(cd "$(dirname "$0")" && pwd)
machine=hmi-playtest-g3
build_dir=$(mktemp -d)
trap 'rm -f -- "$build_dir/server" "$build_dir/client" "$build_dir/probe" "$build_dir/output"; rmdir -- "$build_dir"' EXIT

source ~/qnx800/qnxsdp-env.sh
for program in server client probe; do
    qcc -Vgcc_ntox86_64 -Wall -Wextra -Werror \
        "$source_dir/$program.c" -o "$build_dir/$program"
done

guest_dir="/tmp/c3.${build_dir##*.}"
"$QVM" ssh "$machine" "mkdir $guest_dir && chmod 755 $guest_dir"
"$QVM" put "$machine" "$build_dir/server" "$build_dir/client" "$build_dir/probe" \
    "$source_dir/check-guest.sh" "$guest_dir"
"$QVM" sudo "$machine" "cd $guest_dir && sh check-guest.sh" | tee "$build_dir/output"

read -r server client < <(sed -n 's/^server=\([0-9]*\) client=\([0-9]*\)$/\1 \2/p' "$build_dir/output")
root_probe=$(sed -n '/^Root probe$/,/^Root pidin$/p' "$build_dir/output")
grep -qx "process pid=$client" <<< "$root_probe"
grep -Eq "^pid=$client tid=1 state=STATE_REPLY .* blocker_pid=$server$" <<< "$root_probe"
grep -qx "pid=$client tid=2 state=STATE_NANOSLEEP" <<< "$root_probe"
echo "PASS: blocker equals server and second thread is sleeping"

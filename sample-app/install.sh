#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools/qvm}
set -euo pipefail
app=$(cd "$(dirname "$0")" && pwd)
name=${1:?usage: install.sh <machine name>}

if ! "$QVM" ssh "$name" 'apk info -e gtk4-dev' >/dev/null 2>&1; then
    "$QVM" sudo "$name" apk add gtk4-dev >&2
fi
"$QVM" ssh "$name" 'mkdir -m 700 -p /tmp/cockpit'
"$QVM" put "$name" "$app/cockpit.c" "$app/mediasvc.c" "$app/panel.css" "$app/launch.sh" /tmp/cockpit
"$QVM" ssh "$name" 'cd /tmp/cockpit && cc -std=c11 -O2 -Wall -Wextra -Werror mediasvc.c -o mediasvc &&
    cc -std=c11 -O2 -Wall -Wextra -Werror cockpit.c $(pkg-config --cflags --libs gtk4) -o cockpit'

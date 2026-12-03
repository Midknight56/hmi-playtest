#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Run the agent on an app that ships in the QNX quick start image, not on our sample cockpit.
#   bash tests/target/stock_app.sh <fresh machine name> [app name, default gtk4-widget-factory] [budget, default 60]
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: stock_app.sh <fresh machine name> [app] [budget]}
app=${2:-gtk4-widget-factory}
budget=${3:-60}
[[ $app =~ ^[a-z0-9-]+$ ]] || { echo 'Use a plain executable name' >&2; exit 2; }
python=${PYTHON:-build/venv/bin/python}
[[ -x $python ]] || { echo 'Install the test requirements in build/venv first' >&2; exit 1; }
out=build/stock/"$app"
rm -rf -- "$out"; mkdir -p build/stock

for ((attempt=1; ; ++attempt)); do
    if startup=$(bash scripts/target-up.sh "$name" 2>&1); then break; fi
    if [[ $startup != *'limit reached'* || $attempt -ge 60 ]]; then printf '%s
' "$startup" >&2; exit 1; fi
    sleep 15
done
trap '"$QVM" down "$name" >/dev/null' EXIT
port=${startup##*$'\n'}
launcher=$(mktemp)
cat >"$launcher" <<LAUNCH
# Restart the stock app from a clean state.
slay -f $app 2>/dev/null || true
export GSK_RENDERER=cairo
# The image ships the settings schema sources but no compiled schema file; compile them once.
[ -f /tmp/gschemas/gschemas.compiled ] || { mkdir -p /tmp/gschemas && glib-compile-schemas --targetdir=/tmp/gschemas /usr/share/glib-2.0/schemas; }
export GSETTINGS_SCHEMA_DIR=/tmp/gschemas
$app </dev/null >/tmp/stock-app.log 2>&1 &
sleep 3
pidin -p $app arguments >/dev/null
LAUNCH
"$QVM" put "$name" "$launcher" /tmp/stock-launch.sh
rm -f -- "$launcher"
restart="$QVM ssh $name 'sh /tmp/stock-launch.sh'"
eval "$restart"
status=0
"$python" -B -m agent run --machine "$name" --port "$port" --app "$app" \
    --budget "$budget" --restart "$restart" --out "$out" || status=$?
if (( status == 2 )); then
    "$QVM" ssh "$name" "which $app; ls -l /usr/bin/$app /system/bin/$app 2>&1; pidin -p $app arguments; cat /tmp/stock-app.log" >&2 || :
fi
echo "Stock app $app: agent exit $status (0 clean, 1 findings, 2 setup). Report folder $out"
(( status != 2 ))

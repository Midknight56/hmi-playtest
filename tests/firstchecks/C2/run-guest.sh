#!/bin/sh
set -eu

cd /tmp/c2
ulimit -c 0
app=$1
case "$app" in
    qt) export QT_QPA_PLATFORM=qnx QT_OPENGL=software QT_FORCE_STDERR_LOGGING=1 ;;
    gtk) export GSK_RENDERER=cairo ;;
    plain) ;;
    *) exit 2 ;;
esac

echo "$$" >"$app.pid"
exec "./$app" >"$app.log" 2>&1

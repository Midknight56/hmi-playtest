#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")/.."
repo=$PWD
export PYTHONDONTWRITEBYTECODE=1

session() {
    local stage=$1 status=0
    export TERM=dumb COLUMNS=96 LINES=28 NO_COLOR=1
    export PS4='+ '
    case $stage in
        host)
            set -x
            make -s -C tests/host core OUT="$FILM_RUN/host-core"
            ;;
        clean|freeze)
            export FILM_TRACE=$FILM_RUN/$stage-taps
            export PYTHONPATH=$FILM_SCRATCH:$repo/film:$repo${PYTHONPATH:+:$PYTHONPATH}
            local restart=$FILM_RESTART
            if [[ $stage == freeze ]]; then restart+=' --bugs freeze'; fi
            if [[ $stage == clean ]]; then
                "$QVM" ssh "$FILM_GUEST" \
                    'printf "%s@%s> " "$(id -un)" "$(uname -n)"; set -x; uname -a'
            fi
            set -x
            python -m agent run --machine "$FILM_GUEST" --port "$PLAYTEST_PORT" --app cockpit \
                --budget 60 --restart "$restart" --out "$FILM_RUN/$stage" || status=$?
            { set +x; } 2>/dev/null
            return "$status"
            ;;
        test-on|test-off)
            export PLAYTEST_RESTART=$FILM_RESTART
            export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
            if [[ $stage == test-on ]]; then PLAYTEST_RESTART+=' --bugs freeze'; fi
            set -x
            python -m pytest -q --tb=no -p agent.pytest_plugin \
                "$FILM_RUN/freeze/assets/1/test/test_replay.py" || status=$?
            { set +x; } 2>/dev/null
            return "$status"
            ;;
        *) return 2 ;;
    esac
}

terminal() {
    local stage=$1 expected=$2 receipt=$3 status=0
    script -q -e -m classic -O "$run/$stage.out" -T "$run/$stage.time" \
        -c "bash film/record.sh session $stage" </dev/null >/dev/null || status=$?
    if [[ $status != "$expected" ]] || ! grep -qF -- "$receipt" "$run/$stage.out"; then
        printf 'Unexpected result for %s, status %s. See %s\n' "$stage" "$status" "$run/$stage.out" >&2
        return 1
    fi
}

live() {
    local base=$1 stage
    owned=0
    export QVM=$repo/tools/qvm
    export FILM_GUEST=${PLAYTEST_FILM_VM:-hmi-playtest-g31}
    exec 9>"$base/live.lock"
    flock -n 9 || { echo 'A film capture already owns the guest slot.' >&2; return 1; }
    if "$QVM" list | awk -v name="$FILM_GUEST" \
        '$1 == name && $2 == "active" { found=1 } END { exit !found }'; then
        echo "Guest $FILM_GUEST is already active." >&2
        return 1
    fi

    # Check local tools before taking a guest slot.
    python3 film/render.py browser >/dev/null
    python3 -c 'import pyte'
    source "$HOME/qnx800/qnxsdp-env.sh"
    if [[ ! -x $base/venv/bin/python ]]; then
        python3 -m venv --system-site-packages "$base/venv"
    fi
    export PATH="$base/venv/bin:$PATH"
    if ! python -c 'import pytest, rapidocr_onnxruntime' 2>/dev/null; then
        python -m pip --disable-pip-version-check install 'rapidocr-onnxruntime==1.4.4' pytest
    fi
    make all

    FILM_SCRATCH=$(mktemp -d /tmp/hmi-film.XXXXXXXX)
    export FILM_SCRATCH
    cleanup() {
        if [[ $owned == 1 ]]; then
            "$QVM" down "$FILM_GUEST"
            if "$QVM" list | awk -v name="$FILM_GUEST" \
                '$1 == name && $2 == "active" { found=1 } END { exit !found }'; then
                echo "Guest $FILM_GUEST is still active." >&2
                return 1
            fi
            owned=0
        fi
        if [[ -d $FILM_SCRATCH ]]; then rm -r -- "$FILM_SCRATCH"; fi
    }
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    ln -s "$run" "$FILM_SCRATCH/run"
    ln -s "$repo/sample-app/reset.sh" "$FILM_SCRATCH/reset"
    cat > "$FILM_SCRATCH/sitecustomize.py" <<'PY'
import os
from pathlib import Path

from render import film_trace

film_trace(Path(os.environ["FILM_TRACE"]))
PY
    export FILM_RUN=$FILM_SCRATCH/run
    export FILM_RESTART="bash $FILM_SCRATCH/reset $FILM_GUEST"

    owned=1
    PLAYTEST_PORT=$(scripts/target-up.sh "$FILM_GUEST" 2>"$run/guest.log")
    export PLAYTEST_PORT PLAYTEST_APP=cockpit
    bash sample-app/install.sh "$FILM_GUEST" >>"$run/guest.log" 2>&1
    bash sample-app/reset.sh "$FILM_GUEST" >>"$run/guest.log" 2>&1
    terminal clean 0 '0 findings'
    bash sample-app/reset.sh "$FILM_GUEST" --bugs freeze >>"$run/guest.log" 2>&1
    terminal freeze 1 '1 finding'
    for stage in clean freeze; do
        if [[ ! -s $run/$stage-taps/taps.json ]]; then
            echo "Missing tap capture for $stage. See $run/$stage.out." >&2
            return 1
        fi
    done
    python3 film/render.py report "$run" "$FILM_SCRATCH/browser"
    terminal test-on 1 '1 failed'
    terminal test-off 0 '1 passed'
    cleanup
    trap - EXIT INT TERM
}

case ${1:-} in
    session) session "$2" ;;
    dry)
        run=${2:?output folder required}
        export FILM_RUN=$run
        terminal host 0 'PASS host tiles'
        ;;
    live) run=${2:?output folder required}; live "${3:?film folder required}" ;;
    *) echo 'Use dry or live.' >&2; exit 2 ;;
esac

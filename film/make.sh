#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")/.."
workspace=$(dirname "$PWD")
if [[ ${workspace##*/} == _wt ]]; then workspace=$(dirname "$workspace"); fi
base=$(realpath -m "${FILM_DIR:-$workspace/_data/hmi-playtest/film}")

test_checks() {
    local dry=$base/dry
    mkdir -p "$dry"
    PYTHONDONTWRITEBYTECODE=1 python3 -m doctest film/check.py
    # Put the forbidden text in exactly one video frame.
    ffmpeg -nostdin -v error -y -f lavfi \
        -i color=c=black:s=1280x720:r=10:d=1 \
        -vf "drawtext=text=Climate:x=80:y=80:fontsize=64:fontcolor=white,drawtext=text=sandbox:x=80:y=200:fontsize=72:fontcolor=white:enable='eq(n,4)'" \
        -c:v libx264 -qp 0 "$dry/planted.mp4"
    printf '1\n00:00:00,000 --> 00:00:01,000\nClimate\n' > "$dry/test.srt"
    reject planted "$dry/planted.mp4" "$dry/test.srt" 'forbidden word "sandbox" at 0.40 s'
    ffmpeg -nostdin -v error -y -f lavfi -i color=c=black:s=1280x720:r=10:d=1 \
        -c:v libx264 -threads 1 -qp 0 "$dry/blank.mp4"
    reject blank "$dry/blank.mp4" "$dry/test.srt" 'no cockpit controls or terminal output'
    printf '1\n00:00:00,000 --> 00:00:02,000\nClimate\n' > "$dry/late.srt"
    reject late "$dry/planted.mp4" "$dry/late.srt" 'caption 1 is outside the film'
}

reject() {
    local name=$1 video=$2 subtitles=$3 receipt=$4 log=$base/dry/$1.log
    if bash film/make.sh check "$video" "$subtitles" > "$log" 2>&1; then
        echo "FAIL test: $name passed" >&2
        return 1
    fi
    grep -F -- "$receipt" "$log"
}

dry_run() {
    local dry=$base/dry
    mkdir -p "$dry"
    bash film/record.sh dry "$dry"
    python3 film/render.py dry "$dry" "$dry/hmi-playtest.mp4"
    cat > "$dry/captions.srt" <<'SRT'
1
00:00:00,000 --> 00:00:02,000
Saved cockpit picture

2
00:00:02,000 --> 00:00:06,000
Host command

3
00:00:06,000 --> 00:00:08,000
Saved report picture
SRT
    bash film/make.sh check "$dry/hmi-playtest.mp4" "$dry/captions.srt" | tee "$dry/passing.log"
}

live_run() {
    mkdir -p "$base"
    local run
    run=$(mktemp -d "$base/live.XXXXXXXX")
    printf 'Capture folder: %s\n' "$run"
    bash film/record.sh live "$run" "$base"
    python3 film/render.py live "$run" "$run/hmi-playtest.mp4"
    bash film/make.sh check "$run/hmi-playtest.mp4" film/captions.srt | tee "$run/passing.log"

    mkdir -p evidence/film
    still "$run" 0.9 cockpit
    still "$run" 29 report
    still "$run" 53 generated-test
    cp -- "$run/passing.log" evidence/film/word-check.txt
    # The check's own test: a planted bad frame must fail. Kept apart from the live receipt.
    cp -- "$base/dry/planted.log" evidence/film/check-self-test.txt
    cp -- film/captions.srt "$base/captions.srt"
    cp -- "$run/hmi-playtest.mp4" "$run/export.mp4"
    mv -f -- "$run/export.mp4" "$base/hmi-playtest.mp4"
}

still() {
    ffmpeg -nostdin -v error -y -ss "$2" -i "$1/hmi-playtest.mp4" -frames:v 1 \
        -threads 1 "evidence/film/$3.png"
}

case ${1:-} in
    test) test_checks ;;
    dry) dry_run ;;
    check) python3 film/check.py "${2:-$base/hmi-playtest.mp4}" "${3:-film/captions.srt}" ;;
    '') test_checks; live_run ;;
    *) echo 'Use make.sh, make.sh check, make.sh test or make.sh dry.' >&2; exit 2 ;;
esac

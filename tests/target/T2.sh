#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
QVM=${QVM:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools/qvm}
set -euo pipefail
cd "$(dirname "$0")/../.."
name=${1:?usage: T2.sh <new machine name>}
: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
temp=$(mktemp -d)
started=0
cleanup() {
    local status=$?
    if (( started )); then
        "$QVM" down "$name" >/dev/null || status=1
    fi
    rm -f "$temp/framewin.c" "$temp/framewin" "$temp/reference.png" "$temp/test_tiles"
    rmdir "$temp" || status=1
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

cat >"$temp/framewin.c" <<'C'
#include <screen/screen.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>

#define CHECK(call) do { if ((call) != 0) { perror(#call); return 1; } } while (0)

int main(void) {
    screen_context_t context;
    screen_window_t window;
    screen_display_t display;
    screen_buffer_t buffer;
    int size[2], usage = SCREEN_USAGE_NATIVE, format = SCREEN_FORMAT_RGBA8888;
    int visible = 1;
    CHECK(screen_create_context(&context, SCREEN_APPLICATION_CONTEXT));
    CHECK(screen_create_window(&window, context));
    CHECK(screen_get_window_property_pv(window, SCREEN_PROPERTY_DISPLAY, (void **)&display));
    CHECK(screen_get_display_property_iv(display, SCREEN_PROPERTY_SIZE, size));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_FORMAT, &format));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_USAGE, &usage));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_SIZE, size));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_BUFFER_SIZE, size));
    CHECK(screen_create_window_buffers(window, 1));
    CHECK(screen_get_window_property_pv(window, SCREEN_PROPERTY_RENDER_BUFFERS, (void **)&buffer));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_VISIBLE, &visible));
    const struct timespec poll = {.tv_nsec = 10000000};
    const int background[] = {SCREEN_BLIT_COLOR, (int)0xff2060a0u, SCREEN_BLIT_END};
    const int damage[] = {size[0] - 3, size[1] - 2, 3, 2};
    CHECK(screen_fill(context, buffer, background));
    CHECK(screen_post_window(window, buffer, 0, NULL, SCREEN_WAIT_IDLE));
    puts("READY");
    fflush(stdout);
    const char *requests[] = {"/tmp/t2-next", "/tmp/t2-last"};
    const unsigned colors[] = {0xffd04070u, 0xff30a060u};
    for (int i = 0; i < 2; ++i) {
        while (access(requests[i], F_OK) != 0) nanosleep(&poll, NULL);
        const int patch[] = {
            SCREEN_BLIT_DESTINATION_X, damage[0], SCREEN_BLIT_DESTINATION_Y, damage[1],
            SCREEN_BLIT_DESTINATION_WIDTH, damage[2], SCREEN_BLIT_DESTINATION_HEIGHT, damage[3],
            SCREEN_BLIT_COLOR, (int)colors[i], SCREEN_BLIT_END
        };
        CHECK(screen_fill(context, buffer, patch));
        CHECK(screen_post_window(window, buffer, 0, NULL, SCREEN_WAIT_IDLE));
        printf("POSTED %d\n", i + 1);
        fflush(stdout);
    }
    for (;;) pause();
}
C
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror "$temp/framewin.c" -lscreen -o "$temp/framewin"
port=$(scripts/target-up.sh "$name")
started=1
"$QVM" put "$name" "$temp/framewin" /tmp
"$QVM" ssh "$name" 'chmod 755 /tmp/framewin || exit 1; /tmp/framewin >/tmp/t2.log 2>&1 </dev/null &'

python=${PYTHON:-python3}
if [[ -z ${PYTHON:-} && -x build/venv/bin/python ]]; then python=build/venv/bin/python; fi
target_status=0
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. "$python" - "$name" "$port" "$temp/reference.png" <<'PY' || target_status=$?
from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
import time

from PIL import Image

from agent.probe_client import ProbeClient, ProbeError

name, port, reference = sys.argv[1:]


def guest(command):
    return subprocess.check_output(["qvm", "ssh", name, command], text=True)


def wait_for(marker):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        lines = guest("cat /tmp/t2.log").splitlines()
        if marker in lines:
            return
        time.sleep(0.05)
    raise AssertionError(f"Missing {marker}: {lines}")


def screenshot():
    subprocess.run(["qvm", "shot", name, reference], check=True, stdout=subprocess.DEVNULL)
    with Image.open(reference) as image:
        return image.convert("RGB")


def full_image(frame):
    tile, = frame.tiles
    assert (tile.x, tile.y, tile.width, tile.height) == (0, 0, frame.width, frame.height)
    return Image.frombytes("RGBA", (frame.width, frame.height), tile.pixels)


def delayed_change():
    time.sleep(0.15)
    guest("touch /tmp/t2-last")


try:
    wait_for("READY")
    with ProbeClient("127.0.0.1", int(port)) as client:
        client.hello()
        first = client.get_frame()
        baseline = full_image(first)
        reference_first = screenshot()
        assert reference_first.getpixel((0, 0)) == (32, 96, 160)
        assert baseline.convert("RGB").tobytes() == reference_first.tobytes()
        assert baseline.getchannel("A").getextrema() == (255, 255)
        print("PASS full frame matches independent capture", flush=True)

        guest("touch /tmp/t2-next")
        wait_for("POSTED 1")
        second = client.get_frame(first.frame_id)
        assert second.frame_id != first.frame_id
        image = baseline.copy()
        assert second.tiles
        covered = 0
        for tile in second.tiles:
            assert tile.x + tile.width <= first.width and tile.y + tile.height <= first.height
            covered += tile.width * tile.height
            image.paste(Image.frombytes("RGBA", (tile.width, tile.height), tile.pixels),
                        (tile.x, tile.y))
        assert covered <= 4 * 32 * 32, "Small change sent too many pixels"
        reference_second = screenshot()
        assert reference_second.getpixel((first.width - 1, first.height - 1)) == (208, 64, 112)
        assert image.convert("RGB").tobytes() == reference_second.tobytes()
        assert image.tobytes() == full_image(client.get_frame()).tobytes()

        same = client.get_frame(second.frame_id)
        assert (same.frame_id, same.tiles) == (second.frame_id, ())
        stale = client.get_frame(0xffffffff)
        assert stale.frame_id == second.frame_id
        assert full_image(stale).tobytes() == image.tobytes()
        print("PASS edge change reconstructs exactly, same ID sends nothing, stale ID sends full")

        assert client.wait_for_change(second.frame_id, 0) == (second.frame_id, False)
        began = time.monotonic()
        assert client.wait_for_change(second.frame_id, 120) == (second.frame_id, False)
        assert 0.11 <= time.monotonic() - began < 2, "Probe missed its wait deadline"
        with ThreadPoolExecutor(max_workers=1) as worker:
            update = worker.submit(delayed_change)
            third_id, changed = client.wait_for_change(second.frame_id, 3000)
            update.result()
        assert changed and third_id != second.frame_id
        assert client.wait_for_change(second.frame_id, 0) == (third_id, True)
        third = client.get_frame(second.frame_id)
        assert third.frame_id == third_id and third.tiles
        assert client.get_frame(third_id).tiles == ()
        assert full_image(client.get_frame(first.frame_id)).getpixel(
            (first.width - 1, first.height - 1))[:3] == (48, 160, 96)
        print("PASS zero wait, timeout, new frame during wait and expired frame ID")
except ProbeError as error:
    sys.exit(f"FAIL probe request: code {error.code}, {error}")
PY

host_status=0
if cc -std=c11 -Wall -Wextra -Werror tests/host/test_tiles.c probe/core/proto.c \
    probe/core/tiles.c -o "$temp/test_tiles"; then
    "$temp/test_tiles" || host_status=$?
else
    host_status=$?
fi
(( target_status == 0 && host_status == 0 ))

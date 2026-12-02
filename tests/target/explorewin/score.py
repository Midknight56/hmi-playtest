# SPDX-License-Identifier: Apache-2.0
"""Score a fresh blind tour against the cockpit's visible headings."""
import json
import subprocess
import sys
from collections import defaultdict
from time import monotonic, sleep

from agent.explorer import explore
from agent.probe_client import Action, InputKind, ProbeClient


# Start by trying the already selected Home tab.
SEED = 2
BUDGET = 32
TRUTH = "/tmp/cockpit/truth.json"
PAGE_COUNT = 5
HEADING_BYTE_TOLERANCE = 64


def reset(name, *args):
    return int(subprocess.check_output(
        ["bash", "sample-app/reset.sh", name, *args], text=True
    ).strip())


def truth(name, previous=None):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        result = subprocess.run(["qvm", "ssh", name, "cat", TRUTH],
                                capture_output=True, text=True, check=False)
        if result.returncode == 0:
            page = json.loads(result.stdout)
            if page["screen"] != previous:
                assert page["bugs"] == [], page["bugs"]
                return page
        sleep(0.05)
    raise AssertionError(f"No new cockpit page after {previous}")


def pixels_in(frame, box):
    x, y, width, height = box
    tile, = frame.tiles
    assert (tile.x, tile.y, tile.width, tile.height) == (0, 0, frame.width, frame.height)
    assert 0 <= x < x + width <= frame.width and 0 <= y < y + height <= frame.height
    return b"".join(tile.pixels[(row * frame.width + x) * 4:
                                (row * frame.width + x + width) * 4]
                    for row in range(y, y + height))


def references(name, client):
    page = truth(name)
    assert page["screen"] == "home", page["screen"]
    rows = defaultdict(list)
    for control in page["controls"]:
        if control["role"] == "button":
            rows[control["box"][1]].append(control)
    tabs, = (row for row in rows.values() if len(row) == PAGE_COUNT)
    assert len({tab["text"] for tab in tabs}) == PAGE_COUNT
    headings = {}
    for tab in sorted(tabs, key=lambda control: control["box"][0]):
        if tab["text"] != "Home":
            x, y, width, height = tab["box"]
            for kind in (InputKind.DOWN, InputKind.UP):
                client.inject(Action(kind, x + width // 2, y + height // 2))
            page = truth(name, page["screen"])
        title, = (control for control in page["controls"] if control["role"] == "heading")
        box = title["box"]
        pixels = pixels_in(client.get_frame(), box)
        assert sum(min(pixels[i:i + 3]) >= 182 for i in range(0, len(pixels), 4)) >= 18
        assert page["screen"] not in headings, page["screen"]
        headings[page["screen"]] = box, pixels
    assert len(headings) == PAGE_COUNT
    assert len({pixels for _, pixels in headings.values()}) == PAGE_COUNT
    return headings


def page_name(frame, headings):
    # Tiny changes at glyph edges can appear when a heading is drawn again.
    differences = {
        name: sum(a != b for a, b in zip(pixels_in(frame, box), pixels))
        for name, (box, pixels) in headings.items()
    }
    matches = [name for name, count in differences.items() if count <= HEADING_BYTE_TOLERANCE]
    assert len(matches) == 1, f"Capture {frame.frame_id} matched {matches}. {differences}"
    return matches[0]


def run(name, port):
    calibration_pid = reset(name, "--truth")
    with ProbeClient("127.0.0.1", port) as client:
        client.hello()
        headings = references(name, client)

    pid = reset(name)
    assert pid != calibration_pid
    subprocess.run(["qvm", "ssh", name, "test", "!", "-e", TRUTH], check=True)
    with ProbeClient("127.0.0.1", port) as client:
        client.hello()
        result = explore(client, seed=SEED, budget=BUDGET, pid=pid)
    assert len(result.steps) == BUDGET, len(result.steps)
    start = result.steps[0].before
    assert page_name(start.frame, headings) == "home"
    assert all(earlier.after == later.before for earlier, later in
               zip(result.steps, result.steps[1:]))
    assert all(any(process["pid"] == pid for process in step.facts["processes"])
               for step in result.steps)
    visits = ["home"]
    for step in result.steps:
        try:
            visits.append(page_name(step.after.frame, headings))
        except AssertionError as error:
            raise AssertionError(f"{step.action} after visits {visits}") from error
    first_visits = {name: visits.index(name) for name in headings if name in visits}
    assert set(first_visits) == set(headings), first_visits
    screen_changes = [first for first, second in zip(visits, visits[1:]) if first != second]
    screen_changes.append(visits[-1])
    assert set(screen_changes) == set(headings), screen_changes
    assert len(screen_changes) > len(headings), screen_changes
    assert len({step.after.key for step in result.steps}) < len(result.steps)
    unchanged = 0
    for down, up in zip(result.steps[::2], result.steps[1::2]):
        assert (down.action.kind, up.action.kind) == (InputKind.DOWN, InputKind.UP)
        assert (down.action.x, down.action.y) == (up.action.x, up.action.y)
        unchanged += down.before.key == up.after.key
    assert unchanged > 0, "Expected a completed tap with no effect"
    print(f"PASS T6: {len(headings)} cockpit pages, {BUDGET} inputs, seed {SEED}")
    print(f"Inputs to all {len(headings)} pages: {max(first_visits.values())}")
    print(f"PASS repeated visits and {unchanged} taps with no visible effect")
    print("PASS ordered probe inputs and app facts for every step")


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]))

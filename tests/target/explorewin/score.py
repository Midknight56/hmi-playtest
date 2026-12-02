# SPDX-License-Identifier: Apache-2.0
"""Score the blind tour and paired deep freeze trials."""
import argparse
import json
import os
import subprocess
import sys
from collections import defaultdict
from time import monotonic, sleep
from unittest.mock import patch

from agent.ai import load_adviser
from agent.explorer import explore
from agent.probe_client import Action, InputKind, ProbeClient
from pathlib import Path as _Path
QVM = str(_Path(__file__).resolve().parents[3] / "tools" / "qvm")


# Start by trying the already selected Home tab.
SEED = 2
BUDGET = 32
TRUTH = "/tmp/cockpit/truth.json"
PAGE_COUNT = 5
HEADING_BYTE_TOLERANCE = 64
T9_SEEDS = tuple(range(10))
T9_BUDGET = 60
T9_SWITCH = "deep_freeze"


def reset(name, *args):
    return int(subprocess.check_output(
        ["bash", "sample-app/reset.sh", name, *args], text=True
    ).strip())


def truth(name, previous=None):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        result = subprocess.run([QVM, "ssh", name, "cat", TRUTH],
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
    subprocess.run([QVM, "ssh", name, "test", "!", "-e", TRUTH], check=True)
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


class _Replay:
    def __init__(self, actions):
        self.actions = actions

    def propose(self, view, history):
        return self.actions[len(history)]


def _deep_freeze_trial(name, port, seed, budget=T9_BUDGET, adviser=None):
    pid = reset(name, "--bugs", T9_SWITCH)
    peer = int(subprocess.check_output(
        [QVM, "ssh", name, "cat /tmp/cockpit/peer.pid"], text=True))
    assert peer != pid
    with ProbeClient("127.0.0.1", port) as probe:
        probe.hello()
        assert probe.facts(peer)["processes"][0]["name"] == "mediasvc"
        result = explore(probe, budget=budget, seed=seed, pid=pid, adviser=adviser)
    assert len(result.steps) == budget
    actions = tuple(step.action for step in result.steps)
    hit = next((index for index, step in enumerate(result.steps, 1)
                if any(thread["pid"] == pid and thread["tid"] == 1
                       and thread["state"] == "STATE_REPLY" and thread["blocked_on_pid"] == peer
                       for thread in step.facts["threads"])), None)
    if hit is not None:
        taps = sum(action.kind == InputKind.UP for action in actions[:hit])
        assert taps >= 4, f"Deep freeze after only {taps} taps"
    return hit, actions


def adviser_wins(pairs):
    plain_hits = sum(plain is not None for plain, _ in pairs)
    adviser_hits = sum(adviser is not None for _, adviser in pairs)
    common = [(plain, adviser) for plain, adviser in pairs if plain is not None and adviser is not None]
    return adviser_hits > plain_hits and bool(common) and sum(adviser - plain for plain, adviser in common) < 0


def score_t9(name, port, model, model_port):
    os.environ["PLAYTEST_ADVISER_PORT"] = str(model_port)
    print(f"Switch {T9_SWITCH}. Budget {T9_BUDGET} inputs. Seeds {T9_SEEDS}. "
          f"Fresh app for each run. Model {model}. Local port {model_port}.", flush=True)
    confirmed = set()
    pairs = []
    for seed in T9_SEEDS:
        plain = _deep_freeze_trial(name, port, seed)
        if seed == T9_SEEDS[0]:
            with patch("agent.ai.HTTPConnection.request", side_effect=ConnectionRefusedError):
                fallback = _deep_freeze_trial(name, port, seed, adviser=load_adviser(model))
            assert fallback == plain
            print("PASS unavailable model gives the same inputs as the plain run", flush=True)
        adviser = load_adviser(model)
        advised = _deep_freeze_trial(name, port, seed, adviser=adviser)
        for hit, actions in (plain, advised):
            if hit is not None and actions[:hit] not in confirmed:
                prefix = actions[:hit]
                for _ in range(3):
                    replay_hit, _ = _deep_freeze_trial(name, port, seed, len(prefix), _Replay(prefix))
                    assert replay_hit == hit, (seed, hit, replay_hit)
                confirmed.add(prefix)
        pairs.append((plain[0], advised[0]))
        miss = f">{T9_BUDGET}"
        print(f"Seed {seed}. Plain {plain[0] or miss}. Adviser {advised[0] or miss}. "
              f"Replies used {adviser.replies_used}. Replies ignored {adviser.replies_ignored}.", flush=True)

    plain_hits = sum(plain is not None for plain, _ in pairs)
    adviser_hits = sum(adviser is not None for _, adviser in pairs)
    print(f"Plain reached {plain_hits}/{len(pairs)}. Adviser reached {adviser_hits}/{len(pairs)}. "
          f"Distinct trial paths confirmed {len(confirmed)}.")
    common = [(plain, adviser) for plain, adviser in pairs if plain is not None and adviser is not None]
    if common:
        plain, adviser = zip(*common)
        print(f"Both reached on {len(common)} seeds. Average inputs. "
              f"Plain {sum(plain) / len(common):.2f}. Adviser {sum(adviser) / len(common):.2f}.")
    else:
        print("Both reached on 0 seeds. Paired average unavailable.")
    won = adviser_wins(pairs)
    print("PASS T9. The adviser reached more seeds and used fewer inputs on common seeds."
          if won else "RED T9. The adviser did not meet both win conditions.")
    return 0 if won else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("port", type=int)
    parser.add_argument("--model")
    parser.add_argument("--model-port", type=int)
    args = parser.parse_args()
    if args.model is None:
        run(args.name, args.port)
    else:
        sys.exit(score_t9(args.name, args.port, args.model, args.model_port))

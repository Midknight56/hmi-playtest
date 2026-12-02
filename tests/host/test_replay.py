# SPDX-License-Identifier: Apache-2.0
"""Check fresh replay, input reduction and the generated regression tests."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from dataclasses import replace
from runpy import run_path

import pytest

from agent.oracles import Bug
from agent.probe_client import Action, InputKind
from agent.shrink import reproduces, shrink
from agent.testgen import write_test


A, B, C, D = (Action(InputKind.KEY, value=value, flags=1) for value in range(4))
FACTS = {"cursor": 0, "processes": [], "threads": [], "crashes": [], "logs": []}
CANDIDATE = Bug("cut_text", "screen", "Text is clipped.", (A, B, C, D), FACTS)


@pytest.mark.parametrize("change", [{"kind": "overlap"}, {"screen": "other"}])
def test_reproduces_rejects_a_mismatch_on_the_third_attempt(change):
    drift = replace(CANDIDATE, **change)
    observed = iter(((CANDIDATE,), (CANDIDATE,), (drift,)))
    attempts = []

    def replay(actions):
        attempts.append(tuple(actions))
        return next(observed)

    assert not reproduces(CANDIDATE, (B, D), replay)
    assert attempts == [(B, D)] * 3


def test_shrink_rejects_an_unconfirmed_original():
    observed = iter(((CANDIDATE,), (CANDIDATE,), ()))
    with pytest.raises(ValueError, match="reproduce"):
        shrink(CANDIDATE, lambda actions: next(observed))


def test_shrink_finds_the_shortest_ordered_subsequence():
    shorter = replace(CANDIDATE, actions=(B, D), facts={**FACTS, "cursor": 4})

    def replay(actions):
        actions = tuple(actions)
        if actions in (CANDIDATE.actions, (A, B, C)):
            return (CANDIDATE,)
        if actions == shorter.actions:
            return (shorter,)
        return ()

    assert shrink(CANDIDATE, replay) == shorter


def test_shrink_can_drop_every_input():
    result = shrink(CANDIDATE, lambda actions: (replace(CANDIDATE, actions=tuple(actions)),))
    assert result.actions == ()


def test_shrink_keeps_a_whole_tap_and_drops_an_unmatched_release():
    stray = Action(InputKind.UP, 35, 50)
    down = Action(InputKind.DOWN, 165, 72, contact=2)
    up = Action(InputKind.UP, 165, 72, contact=2)
    bug = replace(CANDIDATE, actions=(stray, A, down, up))
    attempts = []

    def replay(actions):
        attempts.append(tuple(actions))
        return (bug,) if up in actions else ()

    assert shrink(bug, replay).actions == (down, up)
    assert all(stray not in path and (down in path) == (up in path) for path in attempts)
    assert attempts.count((down, up)) == 3


def test_shrink_preserves_the_order_of_interleaved_inputs():
    left = (Action(InputKind.DOWN, 155, 76, contact=1), Action(InputKind.UP, 155, 76, contact=1))
    right = (Action(InputKind.DOWN, 240, 84, contact=2), Action(InputKind.UP, 240, 84, contact=2))
    needed = (left[0], right[0], A, right[1], left[1])
    bug = replace(CANDIDATE, actions=(*needed, B))

    def replay(actions):
        assert (left[0] in actions) == (left[1] in actions)
        assert (right[0] in actions) == (right[1] in actions)
        return (bug,) if tuple(actions) in (needed, bug.actions) else ()

    assert shrink(bug, replay).actions == needed


def test_generated_check_accepts_only_absence_of_the_same_bug(tmp_path):
    action = Action(InputKind.MOVE, 10, 20, contact=3, value=4, flags=5)
    bug = replace(CANDIDATE, screen="a screen with 'quotes'\nand a line", actions=(action, D))
    path = tmp_path / "folder" / "test_case.py"
    assert write_test(bug, path) == path
    checks = [value for name, value in run_path(str(path)).items() if name.startswith("test_")]
    check, = checks

    def replay(actions):
        assert tuple(actions) == bug.actions
        return (replace(bug, screen="other"), replace(bug, kind="overlap"))

    check(replay)
    with pytest.raises(AssertionError, match="cut_text"):
        check(lambda actions: (bug,))


def test_replay_resets_first_and_uses_each_new_process(monkeypatch):
    from agent import shrink as reduction

    pids = iter((41, 42))
    events = []
    steps = (object(), object())

    def reset():
        pid = next(pids)
        events.append(("reset", pid))
        return pid

    class Probe:
        def __init__(self, host, port):
            events.append(("open", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            events.append(("close",))

        def hello(self):
            events.append(("hello",))

    class Oracle:
        def __init__(self, pid):
            events.append(("rules", pid))

        def check(self, history):
            return (CANDIDATE,) if history == steps else ()

    def play(client, *, pid, adviser, budget):
        events.append(("play", pid))
        assert budget == 2
        assert adviser.propose(None, ()) == B
        assert adviser.propose(None, steps[:1]) == D
        return type("RecordedMap", (), {"steps": steps})()

    monkeypatch.setattr(reduction, "ProbeClient", Probe)
    monkeypatch.setattr(reduction, "BugOracle", Oracle)
    monkeypatch.setattr(reduction, "explore", play)
    replay = reduction.make_replay(reset, port=8123)

    for pid in (41, 42):
        assert replay((B, D)) == (CANDIDATE,)
        assert events == [
            ("reset", pid), ("open", "127.0.0.1", 8123), ("hello",),
            ("play", pid), ("close",), ("rules", pid),
        ]
        events.clear()


def cockpit_replay(name, port, switches):
    from agent.shrink import make_replay

    def reset():
        options = ["--bugs", switches] if switches else []
        result = subprocess.check_output(
            ["bash", "sample-app/reset.sh", name, *options], text=True,
        )
        return int(result.strip())

    return make_replay(reset, port=port)


@pytest.fixture
def replay():
    """Supply the requested app reset to a generated test."""
    return cockpit_replay(
        os.environ["PLAYTEST_REPLAY_MACHINE"],
        int(os.environ["PLAYTEST_REPLAY_PORT"]),
        os.environ["PLAYTEST_REPLAY_SWITCHES"],
    )


def run_generated(path, name, port, switches):
    env = {
        **os.environ,
        "PLAYTEST_REPLAY_MACHINE": name,
        "PLAYTEST_REPLAY_PORT": str(port),
        "PLAYTEST_REPLAY_SWITCHES": switches,
    }
    return subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "--tb=short", "--color=no",
         "-p", "test_replay", str(path)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


def run_target(name, port):
    from test_oracles import Route, SCENARIOS

    receipts = Path(os.environ.get("PLAYTEST_T8_RECEIPTS", "build/T8/receipts"))
    receipts.mkdir(parents=True, exist_ok=True)
    for switch, (_, points) in SCENARIOS.items():
        print(f"Checking {switch}", flush=True)
        # Keep one harmless input in the discovery run so the reducer has work.
        route = Route((None, *points))
        actions = route.actions + ((Action(InputKind.POINTER),) if switch == "crash" else ())
        attempts = cockpit_replay(name, port, switch)
        candidate, = (bug for bug in attempts(actions) if bug.kind == switch)
        confirmed = shrink(candidate, attempts)
        path = write_test(confirmed, Path(f"build/8-G/generated/test_{switch}.py"))
        print(f"{switch}: {len(candidate.actions)} to {len(confirmed.actions)} inputs", flush=True)
        for label, switches in (("on", switch), ("off", "")):
            result = run_generated(path, name, port, switches)
            receipt = (
                f"{switch} switch {label}\n"
                f"Inputs before {len(candidate.actions)}. Inputs after {len(confirmed.actions)}.\n"
                f"Test exit {result.returncode}.\n{result.stdout}"
            )
            (receipts / f"{switch}-{label}.txt").write_text(receipt, encoding="utf-8")
            if switches:
                expected = f"AssertionError: Found {confirmed.kind} on screen {confirmed.screen}"
                assert result.returncode == 1 and expected in result.stdout, receipt
            else:
                assert result.returncode == 0 and "1 passed" in result.stdout, receipt
        print(f"PASS T8: {switch} fails with the switch on and passes with it off", flush=True)
    print(f"T8: {len(SCENARIOS)}/{len(SCENARIOS)} generated tests checked", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("port", type=int)
    parser.add_argument("--test", type=Path)
    parser.add_argument("--bugs", default="")
    arguments = parser.parse_args()
    if arguments.test is None:
        run_target(arguments.name, arguments.port)
    else:
        result = run_generated(arguments.test, arguments.name, arguments.port, arguments.bugs)
        print(result.stdout, end="")
        sys.exit(result.returncode)

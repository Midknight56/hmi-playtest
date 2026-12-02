# SPDX-License-Identifier: Apache-2.0
"""Exercise the public command with a local probe and a small fake app."""
import json
import shlex
import socket
import struct
import subprocess
import sys
from pathlib import Path
from runpy import run_path
from socketserver import StreamRequestHandler, TCPServer
from threading import Thread

import pytest

from agent.perception import perceive
from agent.probe_client import Frame, HEADER, InputKind, Message, Tile


APP = "desk"
WIDTH, HEIGHT = 200, 96
BUTTON = b"\x50\x70\x90\xff"
BACKGROUND = b"\x0c\x18\x24\xff"
PIXELS = b"".join(
    BACKGROUND * WIDTH if not 24 <= y < 56
    else BACKGROUND * 40 + BUTTON * 64 + BACKGROUND * 16 + BUTTON * 64 + BACKGROUND * 16
    for y in range(HEIGHT)
)
SCREEN = perceive(Frame(1, WIDTH, HEIGHT, (Tile(0, 0, WIDTH, HEIGHT, PIXELS),))).key


class App:
    def __init__(self, resets):
        self.resets = resets
        self.freeze = True
        self.pid = 100
        self.pressed = False
        self.blocked = False
        self.lookups = []
        self.replayed_taps = []

    def respond(self, kind, body):
        pid = 100 + len(self.resets.read_text().splitlines())
        if pid != self.pid:
            self.pid = pid
            self.pressed = self.blocked = False
        if kind == Message.HELLO:
            return Message.HELLO, b""
        if kind == Message.GET_FRAME:
            since, = struct.unpack("!I", body)
            frame = struct.pack("!5I", 1, WIDTH, HEIGHT, 1, int(since == 0))
            if not since:
                frame += struct.pack("!4I", 0, 0, WIDTH, HEIGHT) + PIXELS
            return Message.FRAME, frame
        if kind == Message.INJECT:
            action, x, y, *_ = struct.unpack("!6I", body)
            if (x, y) == (72, 40):
                if action == InputKind.DOWN:
                    self.pressed = True
                elif action == InputKind.UP and self.pressed:
                    self.pressed = False
                    self.blocked = self.freeze
                    self.replayed_taps.append(pid)
            return Message.ACK, b""
        if kind == Message.WAIT:
            return Message.CHANGE, struct.pack("!2I", 1, 0)
        assert kind == Message.FACTS
        selected, = struct.unpack_from("!I", body)
        if selected == 0:
            self.lookups.append(pid)
        processes = [{"pid": p, "name": name, "memory_bytes": None}
                     for p, name in ((pid, APP), (90, "helper")) if selected in (0, p)]
        threads = ([{"pid": pid, "tid": 1, "state": "STATE_REPLY", "blocked_on_pid": 90}]
                   if selected == pid and self.blocked else [])
        facts = dict(cursor=0, processes=processes, threads=threads, crashes=[], logs=[])
        return Message.FACTS_REPLY, json.dumps(facts).encode()


class Handler(StreamRequestHandler):
    def handle(self):
        while data := self.rfile.read(HEADER.size):
            magic, major, minor, kind, size, sequence = HEADER.unpack(data)
            reply, body = self.server.app.respond(kind, self.rfile.read(size))
            self.wfile.write(HEADER.pack(magic, major, minor, reply, len(body), sequence) + body)


@pytest.fixture
def target(tmp_path):
    resets = tmp_path / "resets"
    resets.touch()
    with TCPServer(("127.0.0.1", 0), Handler) as server:
        server.app = App(resets)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.app, server.server_address[1]
        finally:
            server.shutdown()
            thread.join()


def command(port, out, *options, app=APP, budget=4, machine="local-test"):
    return subprocess.run(
        [sys.executable, "-B", "-m", "agent", "run", "--machine", machine,
         "--port", str(port), "--app", app, "--budget", str(budget),
         "--out", str(out), *options],
        capture_output=True, text=True, timeout=45,
    )


def test_command_confirms_freeze_and_writes_report(target, tmp_path):
    app, port = target
    out = tmp_path / "report"
    reset = f"printf 'reset\\n' >> {shlex.quote(str(app.resets))}"
    result = command(port, out, "--restart", reset)
    assert result.returncode == 1, result.stderr
    assert not result.stderr
    page = (out / "index.html").read_text(encoding="utf-8")
    assert '1 confirmed' in page
    assert page.count('<article class="finding" data-kind="freeze"') == 1
    assert f'data-screen="{SCREEN}"' in page and "helper" in page and "Replay steps" in page
    assert "Tap at (72, 40)" in page and "2 steps before shortening. 1 step after." in page
    image, = list((out / "assets/1/clip").iterdir())
    assert image.stat().st_size > 0
    assert {path.name for path in (out / "assets/1/screens").iterdir()} == {"before.png", "after.png"}
    test, = list((out / "assets/1/test").glob("*.py"))
    assert "test_replayed_bug_is_absent" in test.read_text(encoding="utf-8")
    assert [(action.kind, action.x, action.y) for action in run_path(str(test))["ACTIONS"]] == [
        (InputKind.DOWN, 72, 40), (InputKind.UP, 72, 40),
    ]
    assert "Tap at (152, 40)" in page
    assert image.name in page and test.name in page
    assert {100, 101, 102, 103} <= set(app.replayed_taps)
    assert {100, 101, 102, 103} <= set(app.lookups)


def test_command_without_restart_marks_finding_unconfirmed(target, tmp_path):
    app, port = target
    out = tmp_path / "report"
    result = command(port, out)
    assert result.returncode == 1, result.stderr
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "1 unconfirmed" in page
    assert "Shortening skipped" in page
    assert app.replayed_taps == [100]
    assert not app.resets.read_text()


def test_command_clean_and_missing_app(target, tmp_path):
    app, port = target
    app.freeze = False
    out = tmp_path / "report"
    result = command(port, out)
    assert result.returncode == 0, result.stderr
    assert '<article class="finding"' not in (out / "index.html").read_text(encoding="utf-8")

    result = command(port, tmp_path / "missing", app="missing")
    assert result.returncode == 2
    assert "app is not running" in result.stderr
    assert len(result.stderr.splitlines()) == 1


def test_command_reports_unreachable_probe(tmp_path):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        result = command(listener.getsockname()[1], tmp_path / "report")
    assert result.returncode == 2
    assert "machine is not reachable" in result.stderr
    assert len(result.stderr.splitlines()) == 1


def test_command_reports_restart_failure(target, tmp_path):
    _, port = target
    result = command(port, tmp_path / "report", "--restart", "exit 7")
    assert result.returncode == 2
    assert "restart command exited with status 7" in result.stderr
    assert len(result.stderr.splitlines()) == 1


def test_one_cause_on_two_screen_states_is_one_finding():
    from agent.oracles import Bug
    from agent.probe_client import Action
    from agent.run import _distinct

    tap = Action(InputKind.POINTER, 10, 10)
    long = Bug("freeze", "screen-a", "Go froze the screen for 2.203 s. Blocked on peer.", (tap,) * 6, {})
    short = Bug("freeze", "screen-b", "Go froze the screen for 2.204 s. Blocked on peer.", (tap,) * 3, {})
    other = Bug("freeze", "screen-b", "Stop froze the screen for 2.2 s. Blocked on peer.", (tap,) * 4, {})
    assert _distinct([long, short, other]) == [short, other]


def test_replay_limit_keeps_the_last_path_confirmed_three_times(monkeypatch):
    from agent import run as playtest
    from agent.oracles import Bug
    from agent.probe_client import Action

    monkeypatch.setattr(playtest, "REPLAY_LIMIT", 6)
    tap = (Action(InputKind.DOWN, 44, 53), Action(InputKind.UP, 44, 53))
    extra = (Action(InputKind.DOWN, 205, 112), Action(InputKind.UP, 205, 112))
    bug = Bug("freeze", "example-screen", "The panel froze.", (*extra, *tap), {})
    attempts = []

    def replay(actions):
        attempts.append(tuple(actions))
        return (bug,) if tap[1] in actions else ()

    best, capped = playtest._reduce(bug, replay)
    assert capped and best.actions == bug.actions
    assert len(attempts) == 6
    assert all((tap[0] in path) == (tap[1] in path) for path in attempts)
    assert attempts.count(tap) < 3

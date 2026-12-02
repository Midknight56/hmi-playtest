# SPDX-License-Identifier: Apache-2.0
"""Run exploration, replay and report writing for one running app."""
import re
import subprocess
from json import JSONDecodeError
from pathlib import Path

from PIL import Image

from agent.ai import load_adviser
from agent.explorer import explore
from agent.map import ScreenMap
from agent.oracles import Bug, BugOracle
from agent.oracles.observe import ObservationClient
from agent.probe_client import ProbeClient, ProbeError, ProtocolError
from agent.report import Finding, write_report
from agent.report._labels import ScreenText
from agent.shrink import action_groups, make_replay, shorten
from agent.testgen import write_test


HOST = "127.0.0.1"
REPLAY_LIMIT = 36
PROBE_ERRORS = (OSError, ProbeError, ProtocolError, JSONDecodeError)


class SetupError(RuntimeError):
    """An operator action is needed before the playtest can finish."""


def _find_pid(probe: ProbeClient, app: str) -> int:
    probe.hello()
    pids = [process["pid"] for process in probe.facts()["processes"]
            if process["name"] == app and process["pid"] > 0]
    if not pids:
        raise SetupError(f"The app is not running ({app!r}).")
    if len(pids) != 1:
        raise SetupError(f"Several processes match the app name {app!r}.")
    return pids[0]


def _reset_app(command, machine, port, app, previous_pid):
    def reset():
        nonlocal previous_pid
        try:
            result = subprocess.run(command, shell=True, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=60)
        except subprocess.TimeoutExpired as error:
            raise SetupError("The restart command did not finish within 60 seconds.") from error
        except OSError as error:
            raise SetupError("The restart command could not start.") from error
        if result.returncode:
            raise SetupError(f"The restart command exited with status {result.returncode}.")
        try:
            with ProbeClient(HOST, port) as probe:
                pid = _find_pid(probe, app)
        except PROBE_ERRORS as error:
            raise SetupError(f"The machine is not reachable ({machine!r}, port {port}).") from error
        if pid == previous_pid:
            raise SetupError("The restart command left the same app process running.")
        previous_pid = pid
        return pid
    return reset


def _same_bug(bug: Bug) -> tuple[str, str]:
    # One cause seen on two states of a screen gives the same message with other numbers.
    return bug.kind, re.sub(r"\d+(\.\d+)?", "#", bug.summary)


def _distinct(bugs) -> list[Bug]:
    best = {}
    for bug in bugs:
        key = _same_bug(bug)
        if key not in best or len(bug.actions) < len(best[key].actions):
            best[key] = bug
    return list(best.values())


def _candidates(screens: ScreenMap, pid: int) -> list[Bug]:
    oracle = BugOracle(pid)
    steps = tuple(screens.steps)
    return _distinct(bug for end in range(1, len(steps) + 1) for bug in oracle.check(steps[:end]))


def _reduce(candidate, replay, *, matches=None, on_confirmed=None):
    return shorten(candidate, replay, limit=REPLAY_LIMIT, matches=matches, on_confirmed=on_confirmed)


def _matches_finding(original, seen, origin, trace, text):
    if seen.kind != original.kind:
        return False
    if seen.kind != "freeze":
        return seen.screen == original.screen
    if _same_bug(seen) != _same_bug(original):
        return False
    if seen.screen == original.screen:
        return True

    # A changing value can alter the pixels while the same control still freezes the same screen.
    if len(seen.actions) < 2 or seen.actions[-1] != original.actions[-1]:
        return False
    replayed = trace[len(seen.actions) - 2].before
    title = text.title(origin)
    label = text.tapped(origin, original.actions[-1])
    return (replayed.key == seen.screen and bool(title and label)
            and text.title(replayed) == title and text.tapped(replayed, seen.actions[-1]) == label)


def _write_finding(observed, bug, screens, directory, index, *, trace, capped):
    asset = directory / "assets" / str(index)
    clip = asset / "clip" / "observed.png"
    clip.parent.mkdir(parents=True, exist_ok=True)
    origin = screens.views[observed.screen]
    end = screens.steps[len(observed.actions) - 1].after
    views = (origin,) if origin.key == end.key else (origin, end)
    images = [Image.frombytes("RGBA", (view.frame.width, view.frame.height),
                             view.frame.tiles[0].pixels).convert("RGB") for view in views]
    images[0].save(clip, save_all=True, append_images=images[1:], duration=1500, loop=0)
    test = write_test(bug, asset / "test" / "test_replay.py")
    return Finding(bug, clip, test, steps=trace, capped=capped, observed_screen=observed.screen,
                   original_steps=len(action_groups(observed.actions)) if trace is not None else None)


def _report(screens, findings, out, *, observed_only, rejected, text):
    report = write_report(screens, findings, out, text=text)
    page = report.read_text(encoding="utf-8")
    notes = []
    if observed_only:
        page = page.replace("Confirmed findings", "Unconfirmed findings", 1)
        page = page.replace(f"{len(findings)} confirmed", f"{len(findings)} unconfirmed", 1)
        page = page.replace("No confirmed bugs.", "No bugs observed.", 1)
        notes.append("Shortening skipped. Supply a restart command to confirm these observations.")
    if rejected:
        notes.append(f"Candidates that did not match on three fresh replays: {rejected}.")
    aside = "".join(f'<p class="empty">{note}</p>' for note in notes)
    page = page.replace('<main class="wrap">', f'<main class="wrap">{aside}', 1)
    report.write_text(page, encoding="utf-8")
    return report


def run(*, machine: str, port: int, app: str, budget: int, out: Path,
        restart: str | None = None, adviser: bool = False) -> tuple[Path, int]:
    """Return the offline report and its number of findings."""
    try:
        with ProbeClient(HOST, port) as probe:
            pid = _find_pid(probe, app)
            screens = explore(ObservationClient(probe), budget=budget, pid=pid,
                              adviser=load_adviser() if adviser else None)
    except PROBE_ERRORS as error:
        raise SetupError(f"The machine is not reachable ({machine!r}, port {port}).") from error

    candidates = _candidates(screens, pid)
    latest_trace = confirmed_trace = ()

    def observe(trace):
        nonlocal latest_trace
        latest_trace = trace

    def remember(_bug):
        nonlocal confirmed_trace
        confirmed_trace = latest_trace

    def matches(seen):
        return _matches_finding(candidate, seen, screens.views[candidate.screen], latest_trace, text)

    replay = (make_replay(_reset_app(restart, machine, port, app, pid), port=port, observe=observe)
              if restart else None)
    text = ScreenText()
    findings = []
    rejected = 0
    try:
        for candidate in candidates:
            confirmed_trace = None
            bug, capped = (_reduce(candidate, replay, matches=matches, on_confirmed=remember)
                           if replay else (candidate, False))
            if bug is None:
                rejected += 1
                continue
            findings.append((candidate, bug, confirmed_trace, capped))
        kept = {id(bug) for bug in _distinct(bug for _, bug, _, _ in findings)}
        findings = [finding for finding in findings if id(finding[1]) in kept]
    except PROBE_ERRORS as error:
        raise SetupError(f"The probe connection was lost during replay ({machine!r}).") from error

    try:
        assets = [_write_finding(observed, bug, screens, out, index, trace=trace, capped=capped)
                  for index, (observed, bug, trace, capped) in enumerate(findings, 1)]
        report = _report(screens, assets, out, observed_only=replay is None,
                         rejected=rejected, text=text)
    except OSError as error:
        raise SetupError(f"The report could not be written ({str(out)!r}).") from error
    return report, len(findings)

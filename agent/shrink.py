# SPDX-License-Identifier: Apache-2.0
"""Replay and reduction contracts. Each attempt starts from the same app state."""
from collections.abc import Callable, Sequence
from dataclasses import replace
from itertools import combinations

from agent.explorer import explore
from agent.map import Step
from agent.oracles import Bug, BugOracle
from agent.oracles.observe import ObservationClient
from agent.perception import View
from agent.probe_client import Action, InputKind, ProbeClient

Replay = Callable[[Sequence[Action]], Sequence[Bug]]


class _RecordedActions:
    def __init__(self, actions: tuple[Action, ...]):
        self.actions = actions

    def propose(self, view: View, history: tuple[Step, ...]) -> Action:
        return self.actions[len(history)]


def make_replay(reset: Callable[[], int], *, port: int, host: str = "127.0.0.1",
                observe: Callable[[tuple[Step, ...]], None] | None = None) -> Replay:
    """Build a replay that resets the app and observes its new process on each call."""
    def replay(actions: Sequence[Action]) -> tuple[Bug, ...]:
        recorded = tuple(actions)
        pid = reset()
        with ProbeClient(host, port) as probe:
            probe.hello()
            result = explore(ObservationClient(probe), pid=pid, budget=len(recorded),
                             adviser=_RecordedActions(recorded))
        oracle = BugOracle(pid)
        history = tuple(result.steps)
        if observe is not None:
            observe(history)
        return tuple(bug for end in range(1, len(history) + 1)
                     for bug in oracle.check(history[:end]))

    return replay


def action_groups(actions: Sequence[Action]) -> tuple[tuple[int, ...], ...]:
    """Group each contact's press, movement and release by their original positions."""
    groups = []
    pressed = {}
    for index, action in enumerate(actions):
        if action.kind == InputKind.DOWN:
            group = [index]
            groups.append(group)
            pressed[action.contact] = group
        elif action.kind == InputKind.UP:
            group = pressed.pop(action.contact, None)
            if group is not None:
                group.append(index)
        elif action.kind == InputKind.MOVE and action.contact in pressed:
            pressed[action.contact].append(index)
        else:
            groups.append([index])
    return tuple(tuple(group) for group in groups)


def _confirm(actions: Sequence[Action], replay: Replay, matches: Callable[[Bug], bool]) -> Bug | None:
    match = None
    for _ in range(3):
        match = next((seen for seen in replay(actions)
                      if matches(seen) and (match is None or seen.screen == match.screen)), None)
        if match is None:
            return None
    return match


def reproduces(bug: Bug, actions: Sequence[Action], replay: Replay) -> bool:
    """Return true if three fresh replays produce the same kind and screen."""
    return _confirm(actions, replay, lambda seen: _same_screen(bug, seen)) is not None


def _same_screen(bug: Bug, seen: Bug) -> bool:
    return (seen.kind, seen.screen) == (bug.kind, bug.screen)


class _ReplayLimit(Exception):
    pass


def shorten(bug: Bug, replay: Replay, *, limit: int | None = None,
            matches: Callable[[Bug], bool] | None = None,
            on_confirmed: Callable[[Bug], None] | None = None) -> tuple[Bug | None, bool]:
    """Try shorter paths of whole taps. Keep the last confirmed path if the cap is reached."""
    groups = action_groups(bug.actions)
    tried = set()
    calls = 0
    if matches is None:
        def matches(seen):
            return _same_screen(bug, seen)

    def attempt(actions):
        nonlocal calls
        if calls == limit:
            raise _ReplayLimit
        calls += 1
        return replay(actions)

    def check(selection):
        indices = sorted(index for group in selection for index in group)
        actions = tuple(bug.actions[index] for index in indices)
        if actions in tried:
            return None
        tried.add(actions)
        match = _confirm(actions, attempt, matches)
        if match is not None:
            if on_confirmed is not None:
                on_confirmed(match)
            return replace(match, actions=actions)
        return None

    best = None
    try:
        best = check(groups)
        if best is None:
            return None, False
        best_size = len(groups)

        # Try single taps first and favor pairs that keep the last observed input.
        for length in range(min(best_size, 2)):
            for selection in combinations(groups, length):
                if (match := check(selection)) is not None:
                    return match, False
        if best_size > 2:
            for group in groups[:-1]:
                if (match := check((group, groups[-1]))) is not None:
                    return match, False

        if limit is not None:
            # Quickly find a shorter fallback before checking every smaller size.
            selection = groups
            width = best_size // 2
            while width >= 2 and best_size > 4:
                for start in range(0, best_size, width):
                    trial = selection[:start] + selection[start + width:]
                    if (match := check(trial)) is not None:
                        best, best_size, selection = match, len(trial), trial
                        break
                width //= 2

        for length in range(2, best_size):
            for selection in combinations(groups, length):
                if (match := check(selection)) is not None:
                    return match, False
    except _ReplayLimit:
        return best, True
    return best, False


def shrink(bug: Bug, replay: Replay) -> Bug:
    """Return the shortest confirmed subsequence, or raise if the original fails."""
    best, _ = shorten(bug, replay)
    if best is None:
        raise ValueError("The original inputs did not reproduce the bug on three fresh attempts")
    return best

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
from agent.probe_client import Action, ProbeClient

Replay = Callable[[Sequence[Action]], Sequence[Bug]]


class _RecordedActions:
    def __init__(self, actions: tuple[Action, ...]):
        self.actions = actions

    def propose(self, view: View, history: tuple[Step, ...]) -> Action:
        return self.actions[len(history)]


def make_replay(reset: Callable[[], int], *, port: int, host: str = "127.0.0.1") -> Replay:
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
        return tuple(bug for end in range(1, len(history) + 1)
                     for bug in oracle.check(history[:end]))

    return replay


def _confirm(bug: Bug, actions: Sequence[Action], replay: Replay) -> Bug | None:
    expected = bug.kind, bug.screen
    match = None
    for _ in range(3):
        match = next((seen for seen in replay(actions) if (seen.kind, seen.screen) == expected),
                     None)
        if match is None:
            return None
    return match


def reproduces(bug: Bug, actions: Sequence[Action], replay: Replay) -> bool:
    """Return true if three fresh replays produce the same kind and screen."""
    return _confirm(bug, actions, replay) is not None


def shrink(bug: Bug, replay: Replay) -> Bug:
    """Return the shortest confirmed subsequence, or raise if the original fails."""
    if not reproduces(bug, bug.actions, replay):
        raise ValueError("The original inputs did not reproduce the bug on three fresh attempts")

    # Trying shorter lengths first also finds cases where two inputs must be removed together.
    for length in range(len(bug.actions)):
        tried = set()
        for actions in combinations(bug.actions, length):
            if actions in tried:
                continue
            tried.add(actions)
            match = _confirm(bug, actions, replay)
            if match is not None:
                return replace(match, actions=actions)
    return bug

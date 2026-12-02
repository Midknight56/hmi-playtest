# SPDX-License-Identifier: Apache-2.0
"""Rules that evaluate observed application behavior."""
from abc import ABC, abstractmethod
from dataclasses import dataclass

from agent.map import Step
from agent.perception import View
from agent.probe_client import Action, Facts, InputKind

MIB = 1024 * 1024
WAITING_STATES = {"STATE_SEND", "STATE_REPLY"}


@dataclass(frozen=True)
class Bug:
    """A candidate identified by kind and screen. Replay confirms the action path."""
    kind: str
    screen: str
    summary: str
    actions: tuple[Action, ...]
    facts: Facts


class Oracle(ABC):
    @abstractmethod
    def check(self, history: tuple[Step, ...]) -> tuple[Bug, ...]:
        """Inspect a history ending at the new step. Return new candidates only."""


def _point(action: Action) -> tuple[int, int, int]:
    return action.x, action.y, action.contact


def _tap_ends_at(history: tuple[Step, ...], end: int) -> bool:
    if end < 1:
        return False
    down, up = history[end - 1].action, history[end].action
    return (down.kind == InputKind.DOWN and up.kind == InputKind.UP
            and _point(down) == _point(up))


def blocked_peer(facts: Facts, pid: int, ui_tid: int) -> int | None:
    for thread in facts["threads"]:
        peer = thread["blocked_on_pid"]
        if (thread["pid"] == pid and thread["tid"] == ui_tid
                and thread["state"] in WAITING_STATES and peer and peer != pid):
            return peer
    return None


class BugOracle(Oracle):
    """Evaluate public observations for one app process during an exploration.

    Apps can supply a stable screen name and tell the rules which taps should
    visibly respond. The default has no app specific control expectations.
    """

    def __init__(self, pid: int, *, response_limit_ms: int = 1000, ui_tid: int = 1):
        if response_limit_ms < 0:
            raise ValueError("The response limit cannot be negative")
        self.pid = pid
        self.ui_tid = ui_tid
        self.response_limit_ms = response_limit_ms
        self._last_step = None
        self._last_count = 0
        self._reported: set[tuple[str, str]] = set()

    def screen_name(self, view: View) -> str:
        return view.key

    def action_label(self, view: View, action: Action) -> str:
        return "The tap"

    def expects_change(self, view: View, action: Action) -> bool:
        return False

    def visual_findings(self, view: View) -> tuple[tuple[str, str], ...]:
        return ()

    def _memory(self, step: Step) -> int | None:
        return next((proc["memory_bytes"] for proc in step.facts["processes"]
                     if proc["pid"] == self.pid), None)

    def _memory_growth(self, history: tuple[Step, ...]) -> int | None:
        down, up = history[-2:]
        before, after = self._memory(down), self._memory(up)
        if before is None or after is None or after - before < 4 * MIB:
            return None

        point = _point(up.action)
        label = self.action_label(down.before, up.action)
        floor = before
        for end in range(len(history) - 3, 0, -1):
            previous = history[end]
            mapped = self._memory(previous)
            if mapped is None:
                return None
            if _point(previous.action) == point and _tap_ends_at(history, end):
                prior_down = history[end - 1]
                if self.action_label(prior_down.before, previous.action) == label:
                    prior_bytes = self._memory(prior_down)
                    if prior_bytes is not None and mapped - prior_bytes >= 4 * MIB and mapped <= floor:
                        return (after - before) + (mapped - prior_bytes)
                    return None
            floor = min(floor, mapped)
        return None

    def _findings(self, history: tuple[Step, ...]):
        step = history[-1]
        crash = next((crash for crash in step.facts["crashes"] if crash["pid"] == self.pid), None)
        if crash is not None:
            trigger = next((entry for entry in reversed(history)
                            if entry.action.kind != InputKind.POINTER), step)
            yield "crash", trigger.before, f"The app crashed. {crash['notice']}"
            return

        if _tap_ends_at(history, len(history) - 1):
            origin = history[-2].before
            changed = step.after.key != origin.key
            still = step.after.frame.frame_id == step.before.frame.frame_id
            peer = blocked_peer(step.facts, self.pid, self.ui_tid)
            if still and peer:
                name = next((proc["name"] for proc in step.facts["processes"]
                             if proc["pid"] == peer and proc["name"]), f"process {peer}")
                label = self.action_label(origin, step.action)
                yield ("freeze", origin, f"{label} froze the screen for {step.elapsed_ms / 1000:g} s. "
                       f"The UI thread was blocked on {name}.")
            elif changed and not still and step.elapsed_ms > self.response_limit_ms:
                label = self.action_label(origin, step.action)
                yield ("slow_response", origin, f"{label} took {step.elapsed_ms} ms to show a new frame. "
                       f"The limit is {self.response_limit_ms} ms.")
            elif not changed and not peer and self.expects_change(origin, step.action):
                label = self.action_label(origin, step.action)
                yield "dead_button", origin, f"{label} left the screen unchanged."

            growth = self._memory_growth(history)
            if growth is not None:
                label = self.action_label(origin, step.action)
                yield "memory_growth", origin, f"{label} added {growth / MIB:.1f} MiB across two taps."

        if len(history) == 1 or step.after.key != step.before.key:
            for kind, summary in self.visual_findings(step.after):
                yield kind, step.after, summary

    def check(self, history: tuple[Step, ...]) -> tuple[Bug, ...]:
        if not history:
            return ()
        if (len(history) < self._last_count or
                (self._last_count and history[self._last_count - 1] is not self._last_step)):
            self._reported.clear()
        self._last_step, self._last_count = history[-1], len(history)
        bugs = []
        for kind, view, summary in self._findings(history):
            screen = self.screen_name(view)
            if (kind, screen) not in self._reported:
                actions = tuple(step.action for step in history)
                bugs.append(Bug(kind, screen, summary, actions, history[-1].facts))
                self._reported.add((kind, screen))
        return tuple(bugs)

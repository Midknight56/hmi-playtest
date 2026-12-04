# SPDX-License-Identifier: Apache-2.0
"""Rules that evaluate observed application behavior."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import lru_cache

from agent.map import Step
from agent.perception import View, Widget
from agent.perception.text import read_lines
from agent.probe_client import Action, Facts, InputKind, Process

from .visual import findings, widget_at, widget_label

MIB = 1024 * 1024
# Process memory moves by 128 to 192 KiB between two samples with no tap at all. A change of 1 MiB or
# more is an app response; a smaller one is sampling noise. Leaks are measured in whole MiB.
MEMORY_NOISE = MIB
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


def blocked_thread(facts: Facts, pid: int, ui_tid: int | None = None) -> tuple[int, int] | None:
    """Return (thread, peer process) for a thread of the app waiting on another process.

    With no ui_tid, any thread of the app counts, lowest thread ID first: the caller only asks while
    the frame did not change, so the waiting thread is the one holding the screen."""
    waiting = sorted(
        (thread["tid"], thread["blocked_on_pid"]) for thread in facts["threads"]
        if thread["pid"] == pid and (ui_tid is None or thread["tid"] == ui_tid)
        and thread["state"] in WAITING_STATES
        and thread["blocked_on_pid"] and thread["blocked_on_pid"] != pid
    )
    return waiting[0] if waiting else None


def blocked_peer(facts: Facts, pid: int, ui_tid: int | None = None) -> int | None:
    found = blocked_thread(facts, pid, ui_tid)
    return found[1] if found else None


class BugOracle(Oracle):
    """Evaluate public observations for one app process during an exploration."""

    def __init__(self, pid: int, *, response_limit_ms: int = 1000, ui_tid: int | None = None):
        if response_limit_ms < 0:
            raise ValueError("The response limit cannot be negative")
        self.pid = pid
        self.ui_tid = ui_tid
        self.response_limit_ms = response_limit_ms
        self._last_step = None
        self._last_count = 0
        self._reported: set[tuple[str, str]] = set()
        self._inspected: set[str] = set()
        # The hang in progress: (thread, peer process). Taps made while it lasts are not new freezes.
        self._hang: tuple[int, int] | None = None
        # Faint text on a control waits for a tap on that control: a control that does nothing is
        # disabled, and WCAG 1.4.3 exempts text in inactive controls.
        self._faint_controls: dict[tuple[str, Widget], tuple[View, str]] = {}
        self._read_lines = lru_cache(maxsize=32)(read_lines)

    def _action_label(self, view: View, action: Action) -> str:
        widget = widget_at(view, action)
        label = widget_label(widget, self._read_lines(view)) if widget else ""
        return label or "The tap"

    def _memory(self, step: Step) -> int | None:
        proc = self._process(step.facts)
        return proc["memory_bytes"] if proc is not None else None

    def _memory_growth(self, history: tuple[Step, ...]) -> int | None:
        down, up = history[-2:]
        before, after = self._memory(down), self._memory(up)
        if before is None or after is None or after - before < 4 * MIB:
            return None

        point = _point(up.action)
        label = self._action_label(down.before, up.action)
        floor = before
        for end in range(len(history) - 3, 0, -1):
            previous = history[end]
            mapped = self._memory(previous)
            if mapped is None:
                return None
            if _point(previous.action) == point and _tap_ends_at(history, end):
                prior_down = history[end - 1]
                if self._action_label(prior_down.before, previous.action) == label:
                    prior_bytes = self._memory(prior_down)
                    if prior_bytes is not None and mapped - prior_bytes >= 4 * MIB and mapped <= floor + MEMORY_NOISE:
                        return (after - before) + (mapped - prior_bytes)
                    return None
            floor = min(floor, mapped)
        return None

    @staticmethod
    def _new_frame(down: Step, up: Step) -> bool:
        # A repaint that only removes the pressed style is not a response to the tap.
        return (up.after.frame.frame_id != up.before.frame.frame_id
                and (up.after.key != down.before.key or down.after.key == down.before.key))

    def _app_state(self, facts: Facts):
        # Thread scheduling can change between samples without any app response.
        process = self._process(facts)
        return (
            {key: value for key, value in process.items() if key != "memory_bytes"} if process else None,
            {(thread["tid"], thread["blocked_on_pid"]) for thread in facts["threads"]
             if thread["pid"] == self.pid},
        )

    def _moved(self, earlier: Facts, later: Facts) -> bool:
        """True when the app state changed between two samples, memory noise excluded."""
        if self._app_state(earlier) != self._app_state(later):
            return True
        before, after = self._process(earlier), self._process(later)
        if before is None or after is None:
            return False
        first, second = before["memory_bytes"], after["memory_bytes"]
        if first is None or second is None:
            return first != second
        return abs(second - first) >= MEMORY_NOISE

    def _process(self, facts: Facts) -> Process | None:
        return next((proc for proc in facts["processes"] if proc["pid"] == self.pid), None)

    def _reacted(self, history: tuple[Step, ...], end: int) -> bool:
        down, up = history[end - 1:end + 1]
        before = history[end - 2].facts if end >= 2 else down.facts
        return (up.after.key != down.before.key or self._new_frame(down, up)
                or self._moved(before, down.facts) or self._moved(down.facts, up.facts)
                or any(entry["pid"] == self.pid for step in (down, up)
                       for entry in step.facts["logs"] + step.facts["crashes"]))

    def _dead_button(self, history: tuple[Step, ...], origin: View) -> str | None:
        live = set()
        quiet = {}
        for end, up in enumerate(history):
            if not _tap_ends_at(history, end) or history[end - 1].before.key != origin.key:
                continue
            widget = widget_at(origin, up.action)
            if widget is None or blocked_peer(up.facts, self.pid, self.ui_tid):
                continue
            if self._reacted(history, end):
                live.add(widget)
            else:
                quiet[widget] = up.action
        if live:
            return next((self._action_label(origin, action) for widget, action in quiet.items()
                         if widget not in live), None)
        return None

    def _answered_faint_controls(self, history: tuple[Step, ...]):
        end = len(history) - 1
        if not self._faint_controls or not _tap_ends_at(history, end):
            return
        origin = history[end - 1].before
        control = widget_at(origin, history[end].action)
        waiting = self._faint_controls.pop((origin.key, control), None) if control else None
        if waiting and self._reacted(history, end):
            yield "low_contrast", waiting[0], waiting[1]

    def _findings(self, history: tuple[Step, ...]):
        step = history[-1]
        if blocked_thread(step.facts, self.pid, self.ui_tid) is None:
            self._hang = None
        for view in (step.before, step.after):
            if view.key not in self._inspected:
                self._inspected.add(view.key)
                for kind, summary, control in findings(view, self._read_lines(view)):
                    if kind == "low_contrast" and control is not None:
                        self._faint_controls[(view.key, control)] = (view, summary)
                    else:
                        yield kind, view, summary
        yield from self._answered_faint_controls(history)

        crash = next((crash for crash in step.facts["crashes"] if crash["pid"] == self.pid), None)
        if crash is not None:
            trigger = next((index for index in range(len(history) - 1, -1, -1)
                            if history[index].action.kind != InputKind.POINTER), len(history) - 1)
            if _tap_ends_at(history, trigger):
                trigger -= 1
            origin = history[trigger].before
            yield "crash", origin, f"The app crashed. {crash['notice']}"
            return

        if _tap_ends_at(history, len(history) - 1):
            down = history[-2]
            origin = down.before
            still = step.after.frame.frame_id == step.before.frame.frame_id
            found = blocked_thread(step.facts, self.pid, self.ui_tid)
            peer = found[1] if found else None
            if still and peer:
                # The same thread still waiting on the same process since an earlier freeze is the
                # same hang: a tap on another screen while it lasts adds no finding.
                if self._hang != found:
                    self._hang = found
                    who = "The UI thread" if found[0] == 1 else f"Thread {found[0]}"
                    name = next((proc["name"] for proc in step.facts["processes"]
                                 if proc["pid"] == peer and proc["name"]), f"process {peer}")
                    label = self._action_label(origin, step.action)
                    yield ("freeze", origin, f"{label} froze the screen for {step.elapsed_ms / 1000:g} s. "
                           f"{who} was blocked on {name}.")
            elif self._new_frame(down, step) and step.elapsed_ms > self.response_limit_ms:
                label = self._action_label(origin, step.action)
                yield ("slow_response", origin, f"{label} took {step.elapsed_ms} ms to show a new frame. "
                       f"The limit is {self.response_limit_ms} ms.")
            if not peer and (label := self._dead_button(history, origin)) is not None:
                yield "dead_button", origin, f"{label} changed neither the frame nor the app facts."

            growth = self._memory_growth(history)
            if growth is not None:
                label = self._action_label(origin, step.action)
                yield "memory_growth", origin, f"{label} added {growth / MIB:.1f} MiB across two taps."

    def check(self, history: tuple[Step, ...]) -> tuple[Bug, ...]:
        if not history:
            return ()
        if (len(history) < self._last_count or
                (self._last_count and history[self._last_count - 1] is not self._last_step)):
            self._reported.clear()
            self._inspected.clear()
            self._faint_controls.clear()
            self._hang = None
        self._last_step, self._last_count = history[-1], len(history)
        bugs = []
        for kind, view, summary in self._findings(history):
            screen = view.key
            if (kind, screen) not in self._reported:
                actions = tuple(step.action for step in history)
                bugs.append(Bug(kind, screen, summary, actions, history[-1].facts))
                self._reported.add((kind, screen))
        return tuple(bugs)

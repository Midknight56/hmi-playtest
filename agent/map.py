# SPDX-License-Identifier: Apache-2.0
"""Screens and observed transitions from one exploration run."""
from collections import deque
from dataclasses import dataclass, field

from agent.perception import View
from agent.probe_client import Action, Facts, InputKind


Point = tuple[int, int]


def tap_points(view: View) -> tuple[Point, ...]:
    return tuple((widget.x + widget.width // 2, widget.y + widget.height // 2)
                 for widget in view.widgets)


def _control_marks(view: View) -> dict[Point, bytes]:
    """Sample the marks inside each control, ignoring flat fill and borders."""
    marks = {}
    pixels = view.frame.tiles[0].pixels if view.frame.tiles else b""
    row_bytes = view.frame.width * 4
    for point, widget in zip(tap_points(view), view.widgets):
        if not pixels:
            marks[point] = b""
            continue
        inset = widget.width // 8
        left = widget.x + inset
        right = widget.x + widget.width - inset
        top = widget.y + widget.height // 4
        bottom = widget.y + widget.height * 3 // 4
        mark = bytearray()
        for y in range(top, bottom, 4):
            row = y * row_bytes
            edge = row + (widget.x + inset // 2) * 4
            red, green, blue = pixels[edge:edge + 3]
            for pixel in range(row + left * 4, row + right * 4, 16):
                mark.append(max(abs(pixels[pixel] - red), abs(pixels[pixel + 1] - green),
                                abs(pixels[pixel + 2] - blue)) >= 64)
        marks[point] = bytes(mark)
    return marks


@dataclass(frozen=True)
class Step:
    """One action and its two views. Facts belong to the app after this action."""
    before: View
    action: Action
    after: View
    facts: Facts
    elapsed_ms: int


@dataclass
class ScreenMap:
    """Views by stable key and the ordered steps, including repeated visits."""
    views: dict[str, View] = field(default_factory=dict)
    steps: list[Step] = field(default_factory=list)
    _tap_edges: dict[str, dict[Point, str]] = field(default_factory=dict, init=False, repr=False)
    _marks: dict[str, dict[Point, bytes]] = field(default_factory=dict, init=False, repr=False)
    _switches: set[tuple[Point, bytes]] = field(default_factory=set, init=False, repr=False)

    def record(self, step: Step) -> None:
        """Index both views and append this transition in observation order."""
        self.views.setdefault(step.before.key, step.before)
        self.views.setdefault(step.after.key, step.after)
        if self.steps and step.action.kind == InputKind.UP:
            press = self.steps[-1]
            point = (step.action.x, step.action.y)
            if (press.action.kind == InputKind.DOWN and (press.action.x, press.action.y) == point
                    and press.action.contact == step.action.contact
                    and point in tap_points(press.before)):
                # A press can show transient feedback. Route between completed taps.
                self._tap_edges.setdefault(press.before.key, {})[point] = step.after.key
                if press.before.key != step.after.key:
                    before = self._marks_for(press.before)
                    after = self._marks_for(step.after)
                    if before != after and before[point] == after.get(point):
                        self._switches.add((point, before[point]))
        self.steps.append(step)

    def _marks_for(self, view: View) -> dict[Point, bytes]:
        if view.key not in self._marks:
            self._marks[view.key] = _control_marks(view)
        return self._marks[view.key]

    def untried(self, view: View) -> tuple[Point, ...]:
        tried = self._tap_edges.get(view.key, {})
        return tuple(point for point in tap_points(view) if point not in tried)

    def preferred_untried(self, view: View) -> tuple[Point, ...]:
        """Try controls before repeating a known switch to another view layout."""
        untried = self.untried(view)
        if not self._switches:
            return untried
        marks = self._marks_for(view)
        return tuple(point for point in untried if (point, marks[point]) not in self._switches) or untried

    def next_route_tap(self, view: View) -> Point | None:
        """Return the first tap on a shortest observed route to an untried tap."""
        visited = {view.key}
        pending = deque((key, point) for point, key in self._tap_edges.get(view.key, {}).items())
        while pending:
            key, first = pending.popleft()
            if key in visited:
                continue
            visited.add(key)
            if self.untried(self.views[key]):
                return first
            pending.extend((destination, first) for destination in self._tap_edges.get(key, {}).values())
        return None

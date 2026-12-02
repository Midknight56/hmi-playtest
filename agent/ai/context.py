# SPDX-License-Identifier: Apache-2.0
"""Build a map for the adviser from visible words and completed taps."""
from collections import Counter, defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass

from agent.perception import View
from agent.probe_client import Action, InputKind

Point = tuple[int, int]


@dataclass
class _Screen:
    number: int
    buttons: dict[Point, str]
    text: tuple[str, ...]


class TapContext:
    def __init__(self):
        self._observations: dict[str, _Screen] = {}
        self._layouts: dict[tuple[tuple[Point, str], ...], int] = {}
        self._screens: dict[int, _Screen] = {}
        self._outcomes = defaultdict(Counter)
        self._recent = deque(maxlen=8)
        self._previous: _Screen | None = None
        self._input_count = 0

    def _read(self, view: View) -> _Screen:
        from agent.perception.text import read_lines

        widgets = [widget for widget in view.widgets
                   if 0 <= widget.x < widget.x + widget.width <= view.frame.width
                   and 0 <= widget.y < widget.y + widget.height <= view.frame.height]
        words = [[] for _ in widgets]
        outside = []
        for line in sorted(read_lines(view), key=lambda line: (line.box[1], line.box[0])):
            text = " ".join(line.text.split())
            if not text:
                continue
            left, top, right, bottom = line.box
            containing = [index for index, widget in enumerate(widgets)
                          if widget.x <= left < right <= widget.x + widget.width
                          and widget.y <= top < bottom <= widget.y + widget.height]
            if containing:
                index = min(containing, key=lambda i: widgets[i].width * widgets[i].height)
                words[index].append(text)
            else:
                outside.append(text)
        buttons = {(widget.x + widget.width // 2, widget.y + widget.height // 2): " ".join(lines)
                   for widget, lines in zip(widgets, words)}
        number = self._layouts.setdefault(tuple(buttons.items()), len(self._layouts) + 1)
        return _Screen(number, buttons, tuple(outside))

    def observe(self, view: View, history: Sequence[Action]) -> dict[Point, str]:
        if view.key not in self._observations:
            self._observations[view.key] = self._read(view)
        current = self._observations[view.key]
        previous = self._previous
        if previous is not None and len(history) == self._input_count + 2:
            press, release = history[-2:]
            if (press.kind == InputKind.DOWN and release.kind == InputKind.UP
                    and (press.x, press.y, press.contact) == (release.x, release.y, release.contact)):
                self._record(previous, current, (release.x, release.y))
        self._screens[current.number] = current
        self._previous = current
        self._input_count = len(history)
        return {point: label for point, label in current.buttons.items() if label}

    def _record(self, before: _Screen, after: _Screen, point: Point) -> None:
        button = before.buttons.get(point) or None
        removed = [line for line in before.text if line not in after.text]
        added = [line for line in after.text if line not in before.text]
        status_changed = before.number == after.number and bool(removed or added)
        self._outcomes[before.number][button, after.number, status_changed] += 1
        self._recent.append({"from_screen": before.number, "button": button,
                             "to_screen": after.number,
                             "text_change": {"removed": removed, "added": added}})

    def prompt_data(self) -> dict:
        current = self._previous
        screens = []
        for number, screen in self._screens.items():
            tried = defaultdict(list)
            for (button, destination, status_changed), count in self._outcomes[number].items():
                tried[button].append({"to_screen": destination, "status_changed": status_changed,
                                      "taps": count})
            screens.append({"screen": number, "buttons": [label for label in screen.buttons.values() if label],
                            "text": screen.text,
                            "tried": [{"button": button, "outcomes": outcomes}
                                      for button, outcomes in tried.items()]})
        return {"current_screen": current.number,
                "visible_buttons": [label for label in current.buttons.values() if label],
                "screens": screens, "recent_taps": list(self._recent)}

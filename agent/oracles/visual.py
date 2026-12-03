# SPDX-License-Identifier: Apache-2.0
"""Compare the text and widget boxes visible in a captured frame."""
from itertools import combinations

from agent.perception import View, Widget
from agent.perception.text import Box, TextLine
from agent.probe_client import Action


def _box(widget: Widget) -> Box:
    return widget.x, widget.y, widget.x + widget.width, widget.y + widget.height


def _overlaps(first: Box, second: Box) -> bool:
    return (max(first[0], second[0]) < min(first[2], second[2])
            and max(first[1], second[1]) < min(first[3], second[3]))


def widget_at(view: View, action: Action) -> Widget | None:
    hit = [widget for widget in view.widgets
           if widget.x <= action.x < widget.x + widget.width
           and widget.y <= action.y < widget.y + widget.height]
    if len(hit) == 1:
        return hit[0]
    return None


def _inside(line: TextLine, box: Box) -> bool:
    left, top, right, bottom = line.box
    return box[0] <= (left + right) / 2 < box[2] and box[1] <= (top + bottom) / 2 < box[3]


def widget_label(widget: Widget, lines: tuple[TextLine, ...]) -> str:
    inside = sorted((line for line in lines if _inside(line, _box(widget))),
                    key=lambda line: (line.box[1], line.box[0]))
    return " ".join(line.text for line in inside)


def control_holding(view: View, line: TextLine) -> Widget | None:
    """The button candidate whose box holds this text line, if any."""
    return next((widget for widget in view.widgets if _inside(line, _box(widget))), None)


def findings(view: View, lines: tuple[TextLine, ...]):
    boxes = tuple(map(_box, view.widgets))
    if any(_overlaps(a, b) for a, b in combinations(boxes, 2)):
        yield "overlap", "Two widget boxes overlap in the captured frame.", None
    for line in lines:
        if line.contrast < 3:
            yield "low_contrast", f"{line.text} has a contrast ratio of {line.contrast:.2f} to 1.",                 control_holding(view, line)
        if line.text.rstrip().endswith(("\u2026", "...")):
            yield "cut_text", f"{line.text} ends in an ellipsis.", None
        elif any(_inside(line, box) and min(abs(a - b) for a, b in zip(line.box, box)) <= 2
                 for box in boxes):
            yield "cut_text", f"{line.text} reaches the edge of its widget.", None

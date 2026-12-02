# SPDX-License-Identifier: Apache-2.0
"""Read screen and control names from captured frames."""
from agent.oracles.visual import widget_at, widget_label
from agent.perception import View, Widget
from agent.perception.text import read_lines
from agent.probe_client import Action


class ScreenText:
    def __init__(self):
        self._lines = {}

    def _read(self, view: View):
        if view.key not in self._lines:
            self._lines[view.key] = read_lines(view)
        return self._lines[view.key]

    def title(self, view: View) -> str:
        top_lines = (line for line in self._read(view) if line.box[1] < view.frame.height / 3)
        title = max(top_lines, key=lambda line: (line.box[3] - line.box[1], -line.box[1], -line.box[0]),
                    default=None)
        return title.text.strip() if title else ""

    def label(self, view: View, widget: Widget) -> str:
        return widget.label.strip() or widget_label(widget, self._read(view)).strip()

    def tapped(self, view: View, action: Action) -> str:
        widget = widget_at(view, action)
        return self.label(view, widget) if widget else ""

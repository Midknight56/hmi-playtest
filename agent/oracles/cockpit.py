# SPDX-License-Identifier: Apache-2.0
"""Rules for the visible layout and controls of the example cockpit."""
from itertools import combinations
import re

from agent.oracles import BugOracle
from agent.perception import View, Widget
from agent.perception.text import read_line, rgb_pixels
from agent.probe_client import Action


PAGES = ("home", "climate", "navigation", "media", "alerts")
TAB_SAMPLE_X = (70, 310, 550, 790, 1030)
SELECTED_FILL = (29, 70, 64)
STATUS_REGION = (88, 357, 1168, 445)
ACTIONS = {
    "home": ("Climate",),
    "climate": ("Defrost", "Temp +", "Temp -", "Fan"),
    "navigation": ("Next turn", "Clear route"),
    "media": ("Play or pause", "Next track", "Load cover art"),
    "alerts": ("Acknowledge", "Restore alerts"),
}


def _box(widget: Widget) -> tuple[int, int, int, int]:
    return widget.x, widget.y, widget.x + widget.width, widget.y + widget.height


def _overlaps(first: Widget, second: Widget) -> bool:
    left, top, right, bottom = _box(first)
    x, y, x2, y2 = _box(second)
    return max(left, x) < min(right, x2) and max(top, y) < min(bottom, y2)


def _buttons(view: View) -> tuple[Widget, ...]:
    return tuple(sorted((widget for widget in view.widgets if 530 <= widget.y <= 560),
                        key=lambda widget: widget.x))


class CockpitOracle(BugOracle):
    """Read the selected tab, expected controls and status from public frames."""

    def screen_name(self, view: View) -> str:
        if (view.frame.width, view.frame.height) == (1280, 768):
            pixels = rgb_pixels(view)
            for x, page in zip(TAB_SAMPLE_X, PAGES):
                if tuple(pixels[35, x]) == SELECTED_FILL:
                    return page
        return super().screen_name(view)

    def action_label(self, view: View, action: Action) -> str:
        page = self.screen_name(view)
        for button, label in zip(_buttons(view), ACTIONS.get(page, ())):
            left, top, right, bottom = _box(button)
            if left <= action.x < right and top <= action.y < bottom:
                return label
        return super().action_label(view, action)

    def expects_change(self, view: View, action: Action) -> bool:
        label = self.action_label(view, action)
        if label not in {"Temp +", "Temp -"}:
            return False
        line = read_line(view, STATUS_REGION)
        match = re.match(r"(\d+)\s*C", line.text) if line else None
        if match is None:
            return False
        temperature = int(match[1])
        return 16 <= temperature < 30 if label == "Temp +" else 16 < temperature <= 30

    def visual_findings(self, view: View) -> tuple[tuple[str, str], ...]:
        page = self.screen_name(view)
        if page not in PAGES:
            return ()
        findings = []
        if any(_overlaps(a, b) for a, b in combinations(_buttons(view), 2)):
            findings.append(("overlap", "Two button boxes overlap in the captured frame."))
        if page in {"alerts", "navigation"}:
            line = read_line(view, STATUS_REGION)
            if line and line.contrast < 3:
                findings.append(("low_contrast", f"{line.text} has a contrast ratio of {line.contrast:.2f} to 1."))
            if line and line.text.endswith(("…", "...")) and any(
                    line.touches_right(_box(widget)) for widget in view.widgets):
                findings.append(("cut_text", f"{line.text} reaches the right edge of its widget."))
        return tuple(findings)

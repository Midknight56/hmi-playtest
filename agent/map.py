# SPDX-License-Identifier: Apache-2.0
"""Screens and observed transitions from one exploration run."""
from dataclasses import dataclass, field

from agent.perception import View
from agent.probe_client import Action, Facts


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

    def record(self, step: Step) -> None:
        """Index both views and append this transition in observation order."""
        self.views.setdefault(step.before.key, step.before)
        self.views.setdefault(step.after.key, step.after)
        self.steps.append(step)

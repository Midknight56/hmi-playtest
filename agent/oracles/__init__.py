# SPDX-License-Identifier: Apache-2.0
"""Rules that evaluate observed application behavior."""
from abc import ABC, abstractmethod
from dataclasses import dataclass

from agent.map import Step
from agent.probe_client import Action, Facts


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

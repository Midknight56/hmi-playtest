# SPDX-License-Identifier: Apache-2.0
"""Optional action suggestions for an explorer. A model never confirms a bug."""
from collections.abc import Sequence
from typing import Protocol

from agent.perception import View
from agent.probe_client import Action


class Adviser(Protocol):
    def propose(self, view: View, history: Sequence[Action]) -> Action | None:
        """Return one action to try, or None to use the explorer's default policy."""
        ...


def load_adviser(model: str) -> Adviser:
    """Open the configured model by name. The caller opts in before loading it."""
    raise NotImplementedError

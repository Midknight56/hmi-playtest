# SPDX-License-Identifier: Apache-2.0
"""Drive the probe with a fixed action budget and return an observed map."""
from agent.ai import Adviser
from agent.map import ScreenMap
from agent.probe_client import ProbeClient


def explore(client: ProbeClient, *, budget: int, seed: int = 0, pid: int = 0,
            adviser: Adviser | None = None) -> ScreenMap:
    """Explore the current app until budget actions. Seed breaks ties repeatably.

    The default policy uses widget geometry. The optional adviser proposes actions.
    Return every observed step, including actions that leave the screen unchanged.
    """
    raise NotImplementedError

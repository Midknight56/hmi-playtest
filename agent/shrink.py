# SPDX-License-Identifier: Apache-2.0
"""Replay and reduction contracts. Each attempt starts from the same app state."""
from collections.abc import Callable, Sequence

from agent.oracles import Bug
from agent.probe_client import Action

Replay = Callable[[Sequence[Action]], Sequence[Bug]]


def reproduces(bug: Bug, actions: Sequence[Action], replay: Replay) -> bool:
    """Return true if three fresh replays produce the same kind and screen."""
    raise NotImplementedError


def shrink(bug: Bug, replay: Replay) -> Bug:
    """Return a shorter confirmed action list, or raise ValueError if unconfirmed."""
    raise NotImplementedError

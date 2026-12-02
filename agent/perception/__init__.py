# SPDX-License-Identifier: Apache-2.0
"""Perception returns widget candidates for a fully assembled display frame."""
from dataclasses import dataclass

from agent.probe_client import Frame


@dataclass(frozen=True)
class Widget:
    """A label and display rectangle. Coordinates start at the top left."""
    label: str
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class View:
    """A stable screen key, a full frame and the widgets found in that frame."""
    key: str
    frame: Frame
    widgets: tuple[Widget, ...]


def perceive(frame: Frame) -> View:
    """Find widget rectangles and a stable screen key from a full frame."""
    raise NotImplementedError

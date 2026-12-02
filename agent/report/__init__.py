# SPDX-License-Identifier: Apache-2.0
"""Create an offline report from observations and confirmed bugs."""
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from agent.map import ScreenMap
from agent.oracles import Bug


@dataclass(frozen=True)
class Finding:
    """A confirmed bug, its local clip, and its generated test file."""
    bug: Bug
    clip: Path
    test: Path


def write_report(screens: ScreenMap, findings: Sequence[Finding], directory: Path) -> Path:
    """Write a local HTML page with a map, replay clips, facts and test links."""
    raise NotImplementedError

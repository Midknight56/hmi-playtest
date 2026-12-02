# SPDX-License-Identifier: Apache-2.0
"""Write a regression test for a confirmed application bug."""
from pathlib import Path

from agent.oracles import Bug


def write_test(bug: Bug, destination: Path) -> Path:
    """Write a pytest file to destination. Its replay fixture has the Replay signature.

    The test asserts the confirmed bug is absent after replaying the stored actions.
    Return the created file path.
    """
    raise NotImplementedError

# SPDX-License-Identifier: Apache-2.0
"""Write a regression test for a confirmed application bug."""
from pathlib import Path

from agent.oracles import Bug


def write_test(bug: Bug, destination: Path) -> Path:
    """Write a pytest file to destination. Its replay fixture has the Replay signature.

    The test asserts the confirmed bug is absent after replaying the stored actions.
    Return the created file path.
    """
    actions = "".join(
        f"    Action(InputKind.{action.kind.name}, {action.x}, {action.y}, "
        f"{action.contact}, {action.value}, {action.flags}),\n"
        for action in bug.actions
    )
    source = f'''# SPDX-License-Identifier: Apache-2.0
from agent.probe_client import Action, InputKind


EXPECTED = {(bug.kind, bug.screen)!r}
ACTIONS = (
{actions})


def test_replayed_bug_is_absent(replay):
    observed = replay(ACTIONS)
    kind, screen = EXPECTED
    assert not any((bug.kind, bug.screen) == EXPECTED for bug in observed), (
        f"Found {{kind}} on screen {{screen}}"
    )
'''
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(source, encoding="utf-8", newline="\n")
    return destination

# SPDX-License-Identifier: Apache-2.0
from agent.probe_client import Action, InputKind


EXPECTED = ('dead_button', '46c67c60ea17577339861ba33e5ef75c')
ACTIONS = (
    Action(InputKind.DOWN, 400, 66, 0, 0, 0),
    Action(InputKind.UP, 400, 66, 0, 0, 0),
    Action(InputKind.DOWN, 490, 593, 0, 0, 0),
    Action(InputKind.UP, 490, 593, 0, 0, 0),
    Action(InputKind.DOWN, 790, 593, 0, 0, 0),
    Action(InputKind.UP, 790, 593, 0, 0, 0),
)


def test_replayed_bug_is_absent(replay):
    observed = replay(ACTIONS)
    kind, screen = EXPECTED
    assert not any((bug.kind, bug.screen) == EXPECTED for bug in observed), (
        f"Found {kind} on screen {screen}"
    )

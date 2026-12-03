# SPDX-License-Identifier: Apache-2.0
from agent.probe_client import Action, InputKind


EXPECTED = ('low_contrast', '02ea7ed7d6772856f1c07e4b6c1b029c')
ACTIONS = (
    Action(InputKind.DOWN, 1120, 66, 0, 0, 0),
    Action(InputKind.UP, 1120, 66, 0, 0, 0),
)


def test_replayed_bug_is_absent(replay):
    observed = replay(ACTIONS)
    kind, screen = EXPECTED
    assert not any((bug.kind, bug.screen) == EXPECTED for bug in observed), (
        f"Found {kind} on screen {screen}"
    )

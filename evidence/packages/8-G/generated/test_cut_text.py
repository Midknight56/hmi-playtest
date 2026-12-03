# SPDX-License-Identifier: Apache-2.0
from agent.probe_client import Action, InputKind


EXPECTED = ('cut_text', '5e1c4a51e2e651e8c1957e40393e68dc')
ACTIONS = (
    Action(InputKind.DOWN, 640, 66, 0, 0, 0),
    Action(InputKind.UP, 640, 66, 0, 0, 0),
)


def test_replayed_bug_is_absent(replay):
    observed = replay(ACTIONS)
    kind, screen = EXPECTED
    assert not any((bug.kind, bug.screen) == EXPECTED for bug in observed), (
        f"Found {kind} on screen {screen}"
    )

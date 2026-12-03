# SPDX-License-Identifier: Apache-2.0
from agent.probe_client import Action, InputKind


EXPECTED = ('slow_response', '8aadfde84e8ebf9353a8e2e940b3f6b6')
ACTIONS = (
    Action(InputKind.DOWN, 880, 66, 0, 0, 0),
    Action(InputKind.UP, 880, 66, 0, 0, 0),
    Action(InputKind.DOWN, 490, 593, 0, 0, 0),
    Action(InputKind.UP, 490, 593, 0, 0, 0),
)


def test_replayed_bug_is_absent(replay):
    observed = replay(ACTIONS)
    kind, screen = EXPECTED
    assert not any((bug.kind, bug.screen) == EXPECTED for bug in observed), (
        f"Found {kind} on screen {screen}"
    )

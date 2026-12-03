# SPDX-License-Identifier: Apache-2.0
from agent.probe_client import Action, InputKind


EXPECTED = ('memory_growth', '6b238aae300b6819f56381c42c3aaf8a')
ACTIONS = (
    Action(InputKind.DOWN, 880, 66, 0, 0, 0),
    Action(InputKind.UP, 880, 66, 0, 0, 0),
    Action(InputKind.DOWN, 790, 593, 0, 0, 0),
    Action(InputKind.UP, 790, 593, 0, 0, 0),
    Action(InputKind.DOWN, 790, 593, 0, 0, 0),
    Action(InputKind.UP, 790, 593, 0, 0, 0),
)


def test_replayed_bug_is_absent(replay):
    observed = replay(ACTIONS)
    kind, screen = EXPECTED
    assert not any((bug.kind, bug.screen) == EXPECTED for bug in observed), (
        f"Found {kind} on screen {screen}"
    )

# SPDX-License-Identifier: Apache-2.0
"""Sample replay test for the frozen climate screen."""
from agent.probe_client import Action, InputKind


def test_defrost_responds(replay):
    bugs = replay((Action(InputKind.DOWN, 88, 75, contact=1),
                   Action(InputKind.UP, 88, 75, contact=1)))
    assert not any(bug.kind == "freeze" and bug.screen == "climate" for bug in bugs)

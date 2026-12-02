# SPDX-License-Identifier: Apache-2.0
"""Sample replay test for the settings button."""
from agent.probe_client import Action, InputKind


def test_reset_handles_key(replay):
    bugs = replay((Action(InputKind.KEY, value=13, flags=1),))
    assert not any(bug.kind == "dead_button" and bug.screen == "settings" for bug in bugs)

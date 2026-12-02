# SPDX-License-Identifier: Apache-2.0
"""Sample replay test for the settings crash."""
from agent.probe_client import Action, InputKind


def test_reset_keeps_app_open(replay):
    bugs = replay((Action(InputKind.UP, 94, 103),))
    assert not any(bug.kind == "crash" and bug.screen == "settings" for bug in bugs)

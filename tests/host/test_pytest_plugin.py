# SPDX-License-Identifier: Apache-2.0
"""Check that a generated test can get its replay outside our own suite."""
import socket

import pytest

from agent.probe_client import Action, InputKind
from agent.pytest_plugin import replay_from_env
from agent.run import SetupError


def test_replay_needs_its_settings():
    with pytest.raises(SetupError, match="PLAYTEST_PORT, PLAYTEST_APP and PLAYTEST_RESTART"):
        replay_from_env({"PLAYTEST_PORT": "8000"})


def test_replay_runs_the_restart_command_then_asks_the_probe(tmp_path):
    marker = tmp_path / "restarted"
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    replay = replay_from_env({
        "PLAYTEST_PORT": str(port), "PLAYTEST_APP": "cockpit",
        "PLAYTEST_RESTART": f"touch {marker}",
    })
    with pytest.raises(SetupError, match=f"port {port}"):
        replay((Action(InputKind.DOWN, 1, 1, contact=1), Action(InputKind.UP, 1, 1, contact=1)))
    assert marker.exists()


def test_plugin_is_registered_for_installed_copies():
    from importlib.metadata import entry_points
    assert any(point.value == "agent.pytest_plugin" for point in entry_points(group="pytest11"))

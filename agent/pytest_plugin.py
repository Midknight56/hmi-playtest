# SPDX-License-Identifier: Apache-2.0
"""Give the tests that a playtest report writes their `replay` fixture.

Installing this package registers the plugin with pytest. Set three values and run the test:
PLAYTEST_PORT (the probe's host port), PLAYTEST_APP (the app's process name) and
PLAYTEST_RESTART (a shell command that starts a fresh copy of the app).
"""
import os
from collections.abc import Mapping

import pytest

from agent.run import SetupError, _reset_app
from agent.shrink import Replay, make_replay

NAMES = ("PLAYTEST_PORT", "PLAYTEST_APP", "PLAYTEST_RESTART")


def replay_from_env(environ: Mapping[str, str]) -> Replay:
    """Build a replay that restarts the app and plays the given inputs on it."""
    if not all(environ.get(name) for name in NAMES):
        raise SetupError("Set PLAYTEST_PORT, PLAYTEST_APP and PLAYTEST_RESTART to replay a test.")
    port = int(environ["PLAYTEST_PORT"])
    reset = _reset_app(environ["PLAYTEST_RESTART"], "the test machine", port, environ["PLAYTEST_APP"], None)
    return make_replay(reset, port=port)


@pytest.fixture
def replay() -> Replay:
    """Replay inputs on a fresh copy of the app named by the PLAYTEST_ settings."""
    return replay_from_env(os.environ)

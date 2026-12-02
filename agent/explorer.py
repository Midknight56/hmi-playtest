# SPDX-License-Identifier: Apache-2.0
"""Drive the probe with a fixed action budget and return an observed map."""
from random import Random
from time import monotonic_ns

from agent.ai import Adviser
from agent.map import ScreenMap, Step, tap_points
from agent.perception import View, assemble_frame, perceive
from agent.probe_client import Action, InputKind, ProbeClient


def explore(client: ProbeClient, *, budget: int, seed: int = 0, pid: int = 0,
            adviser: Adviser | None = None) -> ScreenMap:
    """Explore the current app with a budget of individual probe inputs.

    Seed breaks ties repeatably. A default tap uses one press and one release.
    The optional adviser proposes raw inputs. Every input is saved for replay.
    """
    if budget < 0:
        raise ValueError("Action budget cannot be negative")
    view = perceive(client.get_frame())
    result = ScreenMap(views={view.key: view})
    rng = Random(seed)
    history = []
    cursor = 0
    release = None
    for remaining in range(budget, 0, -1):
        if release is not None:
            action, release = release, None
        else:
            action = adviser.propose(view, tuple(history)) if adviser is not None else None
            if action is None:
                if remaining >= 2 and view.widgets:
                    untried = result.preferred_untried(view)
                    point = rng.choice(untried) if untried else result.next_route_tap(view)
                    x, y = point if point is not None else rng.choice(tap_points(view))
                    action = Action(InputKind.DOWN, x, y)
                    release = Action(InputKind.UP, x, y)
                else:
                    action = Action(InputKind.POINTER)

        started = monotonic_ns()
        client.inject(action)
        client.wait_for_change(view.frame.frame_id, 75 if action.kind == InputKind.DOWN else 550)
        elapsed_ms = (monotonic_ns() - started) // 1_000_000
        update = client.get_frame(view.frame.frame_id)
        if update.frame_id == view.frame.frame_id and not update.tiles:
            after = view
        else:
            after = perceive(assemble_frame(update, view.frame))
        facts = client.facts(pid, cursor)
        cursor = facts["cursor"]
        result.record(Step(view, action, after, facts, elapsed_ms))
        history.append(action)
        view = after
    return result

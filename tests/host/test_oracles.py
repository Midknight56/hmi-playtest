# SPDX-License-Identifier: Apache-2.0
"""Check candidate evidence and score the eight cockpit switches on a guest."""
import subprocess
import sys
import unittest

from agent.explorer import explore
from agent.map import Step
from agent.oracles import BugOracle, Oracle
from agent.oracles.cockpit import CockpitOracle
from agent.oracles.observe import ObservationClient
from agent.perception import View
from agent.perception.text import TextLine
from agent.probe_client import Action, Facts, Frame, InputKind, ProbeClient


PID = 42
PEER = 71
MIB = 1024 * 1024
DOWN = Action(InputKind.DOWN, 20, 30)
UP = Action(InputKind.UP, 20, 30)
START = View("start", Frame(1, 1, 1, ()), ())
END = View("end", Frame(2, 1, 1, ()), ())


def facts(memory=0, *, threads=(), crashes=()) -> Facts:
    return {"cursor": 0, "processes": [{"pid": PID, "name": "cockpit",
                                       "memory_bytes": memory},
                                      {"pid": PEER, "name": "mediasvc",
                                       "memory_bytes": 0}],
            "threads": list(threads), "crashes": list(crashes), "logs": []}


def tap(result=END, elapsed=40, *, after_facts=None):
    return (Step(START, DOWN, START, facts(), 0),
            Step(START, UP, result, after_facts or facts(), elapsed))


class OracleTest(unittest.TestCase):
    def test_crash_requires_a_notice_for_the_app(self):
        rules = BugOracle(PID)
        self.assertIsInstance(rules, Oracle)
        self.assertEqual(rules.check(tap(after_facts=facts(crashes=[
            {"pid": PEER, "notice": "other process exited"}]))), ())
        observed = facts(crashes=[{"pid": PID, "notice": "app aborted"}])
        bug, = rules.check(tap(after_facts=observed))
        self.assertEqual((bug.kind, bug.screen, bug.actions, bug.facts),
                         ("crash", START.key, (DOWN, UP), observed))

    def test_freeze_requires_both_a_stalled_frame_and_an_external_wait(self):
        rules = BugOracle(PID)
        blocked = {"pid": PID, "tid": 1, "state": "STATE_REPLY", "blocked_on_pid": PEER}
        self.assertEqual(rules.check(tap(after_facts=facts(threads=[blocked]))), ())
        for thread in ({**blocked, "blocked_on_pid": PID}, {**blocked, "state": "STATE_RECEIVE"},
                       {**blocked, "tid": 2}):
            self.assertEqual(rules.check(tap(START, 4200, after_facts=facts(threads=[thread]))),
                             ())
        bug, = rules.check(tap(START, 4200, after_facts=facts(threads=[blocked])))
        self.assertEqual((bug.kind, bug.screen), ("freeze", START.key))
        self.assertIn("4.2 s", bug.summary)
        self.assertIn("mediasvc", bug.summary)

    def test_slow_response_uses_configured_limit_and_requires_a_new_frame(self):
        self.assertEqual(BugOracle(PID).check(tap(END, 1000)), ())
        self.assertEqual(BugOracle(PID).check(tap(START, 1001)), ())
        self.assertEqual(BugOracle(PID).check(tap(END, 1001))[0].kind, "slow_response")
        self.assertEqual(BugOracle(PID, response_limit_ms=1500).check(tap(END, 1200)), ())

    def test_memory_growth_requires_repeated_increases_on_the_same_control(self):
        rules = BugOracle(PID)
        first, second = tap(after_facts=facts(8 * MIB))
        third = Step(END, DOWN, END, facts(8 * MIB), 0)
        fourth = Step(END, UP, END, facts(16 * MIB), 40)
        self.assertEqual(rules.check((first, second, third)), ())
        bug, = rules.check((first, second, third, fourth))
        self.assertEqual((bug.kind, bug.actions), ("memory_growth", (DOWN, UP, DOWN, UP)))
        freed = Step(END, UP, END, facts(0), 40)
        self.assertEqual(rules.check((first, second, third, freed)), ())
        unrelated = Step(END, Action(InputKind.POINTER), END, facts(8 * MIB), 0)
        bug, = rules.check((first, second, unrelated, third, fourth))
        self.assertEqual(bug.kind, "memory_growth")

    def test_cut_text_requires_right_edge_contact(self):
        inner_edge = (88, 357, 302, 445)
        self.assertTrue(TextLine("Green...", (90, 381, 302, 417), 12.0).touches_right(inner_edge))
        self.assertFalse(TextLine("Green...", (89, 381, 284, 417), 12.0).touches_right(inner_edge))
        self.assertFalse(TextLine("Green...", (90, 300, 302, 340), 12.0).touches_right(inner_edge))


CLIMATE = (400, 66)
NAVIGATION = (640, 66)
MEDIA = (880, 66)
ALERTS = (1120, 66)
SCENARIOS = {
    "crash": ("climate", (CLIMATE, (1090, 593))),
    "freeze": ("climate", (CLIMATE, (188, 593))),
    "dead_button": ("climate", (CLIMATE, (490, 593))),
    "cut_text": ("navigation", (NAVIGATION,)),
    "overlap": ("alerts", (ALERTS,)),
    "slow_response": ("media", (MEDIA, (490, 593))),
    "memory_growth": ("media", (MEDIA, (790, 593), (790, 593), (790, 593))),
    "low_contrast": ("alerts", (ALERTS,)),
}


class Route:
    def __init__(self, points):
        self.actions = tuple(Action(kind, x, y) for x, y in points
                             for kind in (InputKind.DOWN, InputKind.UP))

    def propose(self, view, history):
        if len(history) < len(self.actions):
            return self.actions[len(history)]
        return Action(InputKind.POINTER)


def run_target(name, port):
    found = false_alarms = 0
    failures = []
    for kind, (screen, points) in SCENARIOS.items():
        for planted in (False, True):
            options = ["--bugs", kind] if planted else []
            pid = int(subprocess.check_output(["bash", "sample-app/reset.sh", name, *options],
                                              text=True).strip())
            route = Route(points)
            with ProbeClient("127.0.0.1", port) as client:
                client.hello()
                result = explore(ObservationClient(client), pid=pid, adviser=route,
                                 budget=len(route.actions) + (kind == "crash"))
            rules = CockpitOracle(pid)
            bugs = [bug for end in range(1, len(result.steps) + 1)
                    for bug in rules.check(tuple(result.steps[:end]))]
            actual = {(bug.kind, bug.screen) for bug in bugs}
            expected = {(kind, screen)} if planted else set()
            found += len(expected & actual)
            false_alarms += len(actual - expected)
            if actual != expected:
                failures.append(f"{kind}, switch {'on' if planted else 'off'}: {sorted(actual)}")
            for bug in bugs:
                assert bug.actions == tuple(step.action for step in result.steps[:len(bug.actions)])
                assert bug.facts == result.steps[len(bug.actions) - 1].facts
                if bug.kind == "freeze":
                    assert "Defrost" in bug.summary and "mediasvc" in bug.summary and " s" in bug.summary
            if planted and actual == expected:
                print(f"PASS T7: {kind} on {screen}", flush=True)
    print(f"T7: {found}/{len(SCENARIOS)} planted candidates, {false_alarms} false alarms", flush=True)
    if failures:
        raise AssertionError("\n".join(failures))


if __name__ == "__main__":
    run_target(sys.argv[1], int(sys.argv[2]))

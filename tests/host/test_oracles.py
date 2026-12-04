# SPDX-License-Identifier: Apache-2.0
"""Check candidate evidence and score the eight cockpit switches on a guest."""
import subprocess
import sys
import unittest

from PIL import Image, ImageDraw, ImageFont

from agent.explorer import explore
from agent.map import Step
from agent.oracles import BugOracle, Oracle
from agent.oracles.observe import ObservationClient
from agent.perception import View, perceive
from agent.probe_client import Action, Facts, Frame, InputKind, ProbeClient, Tile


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

    def test_delayed_crash_uses_the_screen_before_the_press(self):
        observed = facts(crashes=[{"pid": PID, "notice": "app aborted"}])
        down = Step(START, DOWN, END, facts(), 0)
        up = Step(END, UP, END, facts(), 40)
        notice = Step(END, Action(InputKind.POINTER), END, observed, 0)
        bug, = BugOracle(PID).check((down, up, notice))
        self.assertEqual((bug.kind, bug.screen), ("crash", START.key))

    def test_freeze_requires_both_a_stalled_frame_and_an_external_wait(self):
        rules = BugOracle(PID)
        blocked = {"pid": PID, "tid": 1, "state": "STATE_REPLY", "blocked_on_pid": PEER}
        self.assertEqual(rules.check(tap(after_facts=facts(threads=[blocked]))), ())
        for thread in ({**blocked, "blocked_on_pid": PID}, {**blocked, "state": "STATE_RECEIVE"},
                       {**blocked, "pid": PEER}):
            self.assertEqual(rules.check(tap(START, 4200, after_facts=facts(threads=[thread]))),
                             ())
        bug, = rules.check(tap(START, 4200, after_facts=facts(threads=[blocked])))
        self.assertEqual((bug.kind, bug.screen), ("freeze", START.key))
        self.assertIn("4.2 s", bug.summary)
        self.assertIn("mediasvc", bug.summary)

    def test_taps_during_one_hang_are_one_freeze_and_a_later_hang_is_another(self):
        blocked = {"pid": PID, "tid": 1, "state": "STATE_REPLY", "blocked_on_pid": PEER}
        stuck, clear = facts(threads=[blocked]), facts()
        screens = [View(f"screen-{number}", Frame(number, 1, 1, ()), ()) for number in range(1, 4)]

        def tap_on(view, observed, elapsed=4200):
            # The frame never changes: the app is waiting on the media service.
            return (Step(view, Action(InputKind.DOWN, 20, 30), view, observed, 0),
                    Step(view, Action(InputKind.UP, 20, 30), view, observed, elapsed))

        # One hang begins on screen 1 and lasts while the explorer taps on three screens.
        during = [*tap_on(screens[0], stuck), *tap_on(screens[1], stuck), *tap_on(screens[2], stuck),
                  *tap_on(screens[1], stuck), *tap_on(screens[0], stuck)]
        bugs = findings(BugOracle(PID), during)
        self.assertEqual([(bug.kind, bug.screen) for bug in bugs], [("freeze", "screen-1")])
        self.assertEqual(len(bugs[0].actions), 2)

        # The service answers, the app runs again, and a second hang on another screen is a new finding.
        later = [*during, *tap_on(screens[0], clear, 40), *tap_on(screens[2], stuck), *tap_on(screens[1], stuck)]
        bugs = findings(BugOracle(PID), later)
        self.assertEqual([(bug.kind, bug.screen) for bug in bugs],
                         [("freeze", "screen-1"), ("freeze", "screen-3")])

    def test_freeze_finds_the_waiting_thread_when_it_is_not_thread_1(self):
        idle = {"pid": PID, "tid": 1, "state": "STATE_RECEIVE", "blocked_on_pid": None}
        waiting = {"pid": PID, "tid": 3, "state": "STATE_REPLY", "blocked_on_pid": PEER}
        bug, = BugOracle(PID).check(tap(START, 4200, after_facts=facts(threads=[idle, waiting])))
        self.assertEqual(bug.kind, "freeze")
        self.assertIn("Thread 3 was blocked on mediasvc", bug.summary)
        # A fixed thread ID still limits the rule to that thread.
        self.assertEqual(BugOracle(PID, ui_tid=1).check(
            tap(START, 4200, after_facts=facts(threads=[idle, waiting]))), ())

    def test_freeze_on_thread_1_keeps_the_ui_thread_wording(self):
        blocked = {"pid": PID, "tid": 1, "state": "STATE_REPLY", "blocked_on_pid": PEER}
        other = {"pid": PID, "tid": 4, "state": "STATE_SEND", "blocked_on_pid": PEER}
        bug, = BugOracle(PID).check(tap(START, 4200, after_facts=facts(threads=[other, blocked])))
        self.assertIn("The UI thread was blocked on mediasvc", bug.summary)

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

    def test_a_dip_of_page_size_between_two_leaking_taps_is_not_a_fix(self):
        # The process memory moves by 128 to 192 KiB between samples with no tap at all.
        noise = 192 * 1024
        first, second = tap(after_facts=facts(8 * MIB))
        third = Step(END, DOWN, END, facts(8 * MIB - noise), 0)
        fourth = Step(END, UP, END, facts(16 * MIB - noise), 40)
        bug, = BugOracle(PID).check((first, second, third, fourth))
        self.assertEqual((bug.kind, bug.actions), ("memory_growth", (DOWN, UP, DOWN, UP)))

    def test_delay_can_repaint_the_same_pixels(self):
        same_screen = View(START.key, Frame(3, 1, 1, ()), ())
        bug, = BugOracle(PID).check(tap(same_screen, 1200))
        self.assertEqual(bug.kind, "slow_response")


def drawn_view(defect="", *, frame_id=10, state=False):
    image = Image.new("RGBA", (720, 420), "#23172d")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 24)
    except OSError:
        font = ImageFont.truetype("arial.ttf", 24)
    draw.rectangle((96, 100, 279, 159), fill="#523826")
    draw.rectangle((242 if defect == "overlap" else 340, 124, 479, 183), fill="#365324")
    if defect == "edge":
        draw.text((95, 113), "Storage", font=font, fill="white")
    else:
        draw.text((112, 113), "Storage..." if defect == "cut_text" else "Reserve",
                  font=font, fill="white")
    draw.text((356, 137), "Release", font=font, fill="white")
    draw.text((39, 248), "Hold open" if state else "Hold ready", font=font, fill="white")
    draw.text((320, 292), "Bay access", font=font,
              fill="#45354e" if defect == "low_contrast" else "white")
    frame = Frame(frame_id, image.width, image.height,
                  (Tile(0, 0, image.width, image.height, image.tobytes()),))
    return perceive(frame)


def findings(rules, steps):
    return [bug for end in range(1, len(steps) + 1) for bug in rules.check(tuple(steps[:end]))]


def tap_evidence(steps):
    evidence = []
    for index in range(3, len(steps)):
        previous, press, release = steps[index - 2:index + 1]
        if release.action.kind != InputKind.UP:
            continue
        snapshots = (previous.facts, press.facts, release.facts)
        changes = [key for key in ("processes", "threads", "logs", "crashes")
                   if snapshots[0][key] != snapshots[1][key] or snapshots[1][key] != snapshots[2][key]]
        evidence.append(f"tap at ({release.action.x}, {release.action.y}), "
                        f"press changed view {press.before.key != press.after.key}, "
                        f"release changed view {press.before.key != release.after.key}, facts {changes}")
    return evidence


class DrawnFrameTest(unittest.TestCase):
    def test_each_visual_rule_on_a_different_layout(self):
        for defect in ("low_contrast", "overlap", "cut_text", "edge", ""):
            with self.subTest(defect=defect):
                view = drawn_view(defect)
                step = Step(view, Action(InputKind.POINTER), view, facts(), 0)
                expected = ({("cut_text" if defect == "edge" else defect, view.key)}
                            if defect else set())
                self.assertEqual({(bug.kind, bug.screen) for bug in BugOracle(PID).check((step,))},
                                 expected)

    def test_checks_the_starting_screen_even_when_the_first_action_leaves_it(self):
        start, end = drawn_view("low_contrast"), drawn_view(frame_id=11)
        step = Step(start, Action(InputKind.POINTER), end, facts(), 0)
        bug, = BugOracle(PID).check((step,))
        self.assertEqual((bug.kind, bug.screen), ("low_contrast", start.key))
        self.assertIn("Bay access", bug.summary)

    def test_dead_button_needs_a_distinct_responding_button_on_its_screen(self):
        start, end = drawn_view(), drawn_view(frame_id=11, state=True)
        first = (Action(InputKind.DOWN, 150, 130), Action(InputKind.UP, 150, 130))
        peer = (Action(InputKind.DOWN, 390, 150), Action(InputKind.UP, 390, 150))
        down = Step(start, first[0], start, facts(), 0)
        up = Step(start, first[1], start, facts(), 40)
        peer_down = Step(start, peer[0], start, facts(), 0)
        peer_up = Step(start, peer[1], end, facts(), 40)
        self.assertEqual(findings(BugOracle(PID), (down, up)), [])
        bug, = findings(BugOracle(PID), (down, up, peer_down, peer_up))
        self.assertEqual((bug.kind, bug.screen, bug.actions), ("dead_button", start.key, first + peer))
        self.assertIn("Reserve", bug.summary)
        changed_facts = Step(start, first[1], start, facts(MIB), 40)
        self.assertEqual(findings(BugOracle(PID), (down, changed_facts, peer_down, peer_up)), [])
        # Memory that moves by less than 1 MiB with no app response is sampling noise, not a response.
        jitter = Step(start, first[1], start, facts(192 * 1024), 40)
        bug, = findings(BugOracle(PID), (down, jitter, peer_down, peer_up))
        self.assertEqual((bug.kind, bug.screen), ("dead_button", start.key))
        counter = View(start.key, Frame(12, start.frame.width, start.frame.height,
                                       start.frame.tiles), start.widgets)
        painted = Step(start, first[1], counter, facts(), 40)
        self.assertEqual(findings(BugOracle(PID), (down, painted, peer_down, peer_up)), [])
        committed = Step(start, first[0], end, facts(), 0)
        released = Step(end, first[1], end, facts(), 40)
        self.assertEqual(findings(BugOracle(PID), (committed, released, peer_down, peer_up)), [])


# Centres of the controls in the cockpit: menu rail on the left, two columns of actions on the right.
CLIMATE = (160, 220)
NAVIGATION = (160, 348)
MEDIA = (160, 476)
ALERTS = (160, 604)
FIRST, SECOND, THIRD, FOURTH = (562, 506), (1014, 506), (562, 646), (1014, 646)
SCENARIOS = {
    "crash": ("climate", (CLIMATE, FOURTH)),
    "freeze": ("climate", (CLIMATE, FIRST)),
    # Let the new view settle before comparing two controls on it.
    "dead_button": ("climate", (CLIMATE, None, SECOND, THIRD)),
    "cut_text": ("navigation", (NAVIGATION,)),
    "overlap": ("alerts", (ALERTS,)),
    "slow_response": ("media", (MEDIA, SECOND)),
    "memory_growth": ("media", (MEDIA, THIRD, THIRD)),
    "low_contrast": ("alerts", (ALERTS,)),
}


class Route:
    def __init__(self, points):
        actions = []
        for point in points:
            if point is None:
                actions.append(Action(InputKind.POINTER))
            else:
                actions.extend(Action(kind, *point) for kind in (InputKind.DOWN, InputKind.UP))
        self.actions = tuple(actions)

    def propose(self, view, history):
        if len(history) < len(self.actions):
            return self.actions[len(history)]
        return Action(InputKind.POINTER)


def run_target(name, port):
    found = false_alarms = 0
    failures = []
    clean = (CLIMATE, None, SECOND, THIRD, FIRST, FOURTH,
             NAVIGATION, FIRST, SECOND, MEDIA, FIRST,
             SECOND, THIRD, THIRD, ALERTS, FIRST, SECOND)
    for kind, (screen, points) in [*SCENARIOS.items(), ("", ("all five screens", clean))]:
        options = ["--bugs", kind] if kind else []
        pid = int(subprocess.check_output(["bash", "sample-app/reset.sh", name, *options],
                                          text=True).strip())
        route = Route(points)
        with ProbeClient("127.0.0.1", port) as client:
            client.hello()
            result = explore(ObservationClient(client), pid=pid, adviser=route,
                             budget=len(route.actions) + (kind == "crash"))
        bugs = findings(BugOracle(pid), result.steps)
        actual = {(bug.kind, bug.screen) for bug in bugs}
        trigger = result.steps[1].after
        if kind == "memory_growth":
            trigger = result.steps[4].before
        elif kind == "dead_button":
            trigger = result.steps[3].before
        expected = {(kind, trigger.key)} if kind else set()
        if not kind:
            opened = {result.steps[0].before.key, *(step.after.key for step in result.steps
                      if step.action.kind == InputKind.UP and
                      (step.action.x, step.action.y) in (CLIMATE, NAVIGATION, MEDIA, ALERTS))}
            assert len(opened) == 5, "The clean tour must open five distinct screens"
        found += len(expected & actual)
        false_alarms += len(actual - expected)
        for bug in bugs:
            assert bug.actions == tuple(step.action for step in result.steps[:len(bug.actions)])
            assert bug.facts == result.steps[len(bug.actions) - 1].facts
            if bug.kind == "freeze" and not all(word in bug.summary for word in ("Defrost", "mediasvc", " s")):
                failures.append("freeze summary is missing the control, peer or duration")
        description = f"{kind} on {screen}" if kind else f"all switches off on {screen}"
        if actual == expected:
            print(f"PASS T7: {description}", flush=True)
        else:
            unexpected = [f"{bug.kind}: {bug.summary}" for bug in bugs
                          if (bug.kind, bug.screen) not in expected]
            failures.append(f"{description}: found {len(expected & actual)}, unexpected {unexpected}")
            if kind == "dead_button":
                failures.extend(tap_evidence(result.steps))
    print(f"T7: {found}/{len(SCENARIOS)} planted candidates, {false_alarms} false alarms", flush=True)
    if failures:
        raise AssertionError("\n".join(failures))


if __name__ == "__main__":
    run_target(sys.argv[1], int(sys.argv[2]))


class DisabledControlTest(unittest.TestCase):
    """The greyed out Run button of gtk4-demo (from the QNX image) is disabled, not a contrast bug."""

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from agent.perception.text import read_lines
        image = Image.open(Path(__file__).parent / "fixtures/gtk4-demo-disabled-run.png").convert("RGBA")
        frame = Frame(20, image.width, image.height,
                      (Tile(0, 0, image.width, image.height, image.tobytes()),))
        cls.view = perceive(frame)
        run, = [line for line in read_lines(cls.view) if line.text.strip() == "Run"]
        cls.assert_low = run.contrast < 3
        left, top, right, bottom = run.box
        x, y = int((left + right) // 2), int((top + bottom) // 2)
        cls.press = (Action(InputKind.DOWN, x, y), Action(InputKind.UP, x, y))

    def steps(self, after):
        down, up = self.press
        return (Step(self.view, down, self.view, facts(), 0), Step(self.view, up, after, facts(), 40))

    def contrast_bugs(self, steps):
        return [bug for bug in findings(BugOracle(PID), steps) if bug.kind == "low_contrast"]

    def test_the_run_label_is_faint(self):
        self.assertTrue(self.assert_low)

    def test_faint_text_on_a_control_that_did_nothing_is_not_a_bug(self):
        self.assertEqual(self.contrast_bugs(self.steps(self.view)), [])

    def test_faint_text_on_a_control_that_answered_is_a_bug(self):
        bug, = self.contrast_bugs(self.steps(END))
        self.assertIn("Run has a contrast ratio", bug.summary)

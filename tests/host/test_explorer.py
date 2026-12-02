# SPDX-License-Identifier: Apache-2.0
import unittest

from agent.explorer import explore
from agent.map import ScreenMap, Step
from agent.perception import perceive
from agent.probe_client import Action, Facts, Frame, InputKind, Tile


WIDTH, HEIGHT = 320, 120
SCREENS = ("Home", "Route", "Systems", "Alerts", "Flight")
BOXES = tuple((12 + i * 61, 64, 50, 36) for i in range(len(SCREENS)))
PID = 27


def painted_frame(width, height, rectangles, frame_id=1):
    pixels = bytearray(b"\x0c\x1b\x2a\xff" * width * height)
    for x, y, w, h, color in rectangles:
        for row in range(y, y + h):
            start = (row * width + x) * 4
            pixels[start:start + w * 4] = color * w
    return Frame(frame_id, width, height, (Tile(0, 0, width, height, bytes(pixels)),))


def screen(index, frame_id=1):
    rectangles = [(12, 16, 92, 14, bytes((140 + index, 200, 240, 255)))]
    for x, y, width, height in BOXES:
        rectangles.append((x, y, width, height, b"\x25\x49\x61\xff"))
        rectangles.append((x + 12, y + 14, 20, 8, b"\xf4\xfb\xff\xff"))
    return painted_frame(WIDTH, HEIGHT, rectangles, frame_id)


class CockpitClient:
    def __init__(self):
        self.state = 0
        self.frame_id = 1
        self.actions = []
        self.pressed = {}
        self.frames_requested = []
        self.facts_requested = []

    def get_frame(self, since_id=0):
        self.frames_requested.append(since_id)
        full = screen(self.state, self.frame_id)
        if not since_id:
            return full
        if since_id == self.frame_id:
            return Frame(self.frame_id, WIDTH, HEIGHT, ())
        rows = full.tiles[0].pixels[:32 * WIDTH * 4]
        return Frame(self.frame_id, WIDTH, HEIGHT, (Tile(0, 0, WIDTH, 32, rows),))

    def inject(self, action):
        self.actions.append(action)
        point = (action.x, action.y)
        if action.kind == InputKind.DOWN:
            assert action.contact not in self.pressed
            self.pressed[action.contact] = point
        elif action.kind == InputKind.UP:
            assert self.pressed.pop(action.contact) == point
            for index, (x, y, width, height) in enumerate(BOXES):
                if x <= action.x < x + width and y <= action.y < y + height:
                    if index != self.state:
                        self.state = index
                        self.frame_id += 1
                    break

    def wait_for_change(self, since_id, timeout_ms):
        assert timeout_ms >= 0
        return self.frame_id, self.frame_id != since_id

    def facts(self, pid=0, after_cursor=0) -> Facts:
        self.facts_requested.append((pid, after_cursor))
        return {"cursor": after_cursor + 1, "processes": [], "threads": [],
                "crashes": [], "logs": []}


class RouteClient(CockpitClient):
    """A small app whose controls reuse positions and whose title never changes."""

    def __init__(self, routes):
        super().__init__()
        self.routes = routes
        self.taps = []

    def get_frame(self, since_id=0):
        if since_id == self.frame_id:
            return Frame(self.frame_id, WIDTH, HEIGHT, ())
        fill = b"\x25\x49\x61\xff"
        rectangles = [(12, 8, 92, 8, b"\xf4\xfb\xff\xff"),
                      (12, 32, 12 + self.state * 9, 8, b"\xf4\xfb\xff\xff")]
        rectangles.extend((*BOXES[index], fill) for index in self.routes[self.state])
        return painted_frame(WIDTH, HEIGHT, rectangles, self.frame_id)

    def inject(self, action):
        self.actions.append(action)
        if action.kind != InputKind.UP:
            return
        index = next(index for index, (x, y, width, height) in enumerate(BOXES)
                     if x <= action.x < x + width and y <= action.y < y + height)
        self.taps.append((self.state, index))
        destination = self.routes[self.state][index]
        if destination != self.state:
            self.state = destination
            self.frame_id += 1


class ExplorerTest(unittest.TestCase):
    def test_status_change_makes_the_same_control_untried_again(self):
        client = RouteClient({0: {0: 1, 1: 0}, 1: {0: 2, 1: 1},
                              2: {0: 3, 1: 2}, 3: {}})
        explore(client, budget=6, seed=2)
        self.assertEqual(client.taps, [(0, 0), (1, 0), (2, 0)])
        self.assertEqual(client.state, 3)

    def test_explorer_tries_controls_before_a_known_screen_switch(self):
        client = RouteClient({0: {0: 1}, 1: {0: 0, 1: 2}, 2: {0: 0, 1: 3}, 3: {}})
        explore(client, budget=6, seed=2)
        self.assertEqual(client.taps, [(0, 0), (1, 1), (2, 1)])

    def test_exhausted_states_use_the_shortest_known_route_to_an_untried_control(self):
        client = RouteClient({0: {0: 1, 1: 1, 2: 1, 3: 4}, 1: {0: 0, 1: 2},
                              2: {0: 0}, 4: {}})
        explore(client, budget=16, seed=6)
        self.assertEqual(client.taps, [(0, 0), (1, 1), (2, 0), (0, 1), (1, 0),
                                       (0, 2), (1, 0), (0, 3)])

    def test_plain_tour_is_repeatable_and_keeps_every_action(self):
        expected = {tile.pixels: name for i, name in enumerate(SCREENS)
                    for tile in screen(i).tiles}
        paths = []
        for _ in range(2):
            client = CockpitClient()
            result = explore(client, seed=13, budget=33, pid=PID)
            visited = [expected[step.after.frame.tiles[0].pixels] for step in result.steps]
            self.assertEqual(set(visited), set(SCREENS))
            self.assertEqual(len(result.views), len(SCREENS))
            self.assertEqual(len(result.steps), 33)
            self.assertEqual([step.action for step in result.steps], client.actions)
            self.assertTrue(any(step.action.kind == InputKind.UP and
                                step.before.key == step.after.key for step in result.steps))
            self.assertGreater(visited.count("Home"), 1)
            self.assertFalse(client.pressed)
            self.assertTrue(all(client.frames_requested[1:]))
            self.assertEqual(client.facts_requested, [(PID, i) for i in range(33)])
            self.assertTrue(all(first.after == second.before
                                for first, second in zip(result.steps, result.steps[1:])))
            paths.append((visited, client.actions))
        self.assertEqual(paths[0], paths[1])

    def test_perception_uses_pixels_and_ignores_frame_id_and_tile_layout(self):
        first = screen(0)
        base = perceive(first)
        rows = first.tiles[0].pixels
        split = 60 * WIDTH * 4
        retiled = Frame(70, WIDTH, HEIGHT, (Tile(0, 60, WIDTH, 60, rows[split:]),
                                            Tile(0, 0, WIDTH, 60, rows[:split])))
        self.assertEqual(base.key, perceive(retiled).key)
        self.assertNotEqual(base.key, perceive(screen(1)).key)
        self.assertEqual(len(base.widgets), len(BOXES))
        for widget, (x, y, width, height) in zip(base.widgets, BOXES):
            self.assertLessEqual(x, widget.x + widget.width // 2)
            self.assertLess(widget.x + widget.width // 2, x + width)
            self.assertLessEqual(y, widget.y + widget.height // 2)
            self.assertLess(widget.y + widget.height // 2, y + height)

    def test_record_retains_unchanged_and_repeated_steps(self):
        before, after = perceive(screen(0)), perceive(screen(1, 2))
        returned = perceive(screen(0, 3))
        action = Action(InputKind.KEY, value=9, flags=1)
        facts = CockpitClient().facts()
        steps = [Step(before, action, before, facts, 0),
                 Step(before, action, after, facts, 1),
                 Step(after, action, returned, facts, 2)]
        result = ScreenMap()
        for step in steps:
            result.record(step)
        self.assertEqual(result.steps, steps)
        self.assertEqual(set(result.views), {before.key, after.key})

    def test_perception_finds_large_buttons_and_excludes_a_wide_panel(self):
        fill = b"\x25\x49\x61\xff"
        buttons = [(64 + column * 392, 192 + row * 174, 368, 144, fill)
                   for row in range(2) for column in range(3)]
        frame = painted_frame(1280, 768, buttons + [(48, 545, 704, 143, fill),
                                                   (246, 700, 900, 8, fill)])
        widgets = perceive(frame).widgets
        self.assertEqual(len(widgets), len(buttons))
        for widget, (x, y, w, h, _) in zip(widgets, buttons):
            center_x = widget.x + widget.width // 2
            center_y = widget.y + widget.height // 2
            self.assertTrue(x <= center_x < x + w and y <= center_y < y + h)

    def test_adviser_gets_action_history_and_can_defer(self):
        proposals = []
        action = Action(InputKind.KEY, value=9, flags=1)

        class Adviser:
            def propose(self, view, history):
                proposals.append((view.key, tuple(history)))
                return action if len(proposals) == 1 else None

        client = CockpitClient()
        explore(client, seed=13, budget=3, adviser=Adviser())
        self.assertEqual(client.actions[0], action)
        self.assertEqual(proposals[0][1], ())
        self.assertEqual(proposals[1][1], (action,))
        self.assertEqual([entry.kind for entry in client.actions],
                         [InputKind.KEY, InputKind.DOWN, InputKind.UP])

    def test_zero_budget_records_the_start_view(self):
        client = CockpitClient()
        result = explore(client, budget=0)
        self.assertEqual(len(result.views), 1)
        self.assertEqual(result.steps, [])
        self.assertEqual(client.actions, [])

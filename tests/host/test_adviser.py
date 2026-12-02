# SPDX-License-Identifier: Apache-2.0
"""Check the optional adviser and score paired cockpit runs."""
import base64
import json
import unittest
from unittest.mock import patch

from agent.ai import load_adviser
from agent.perception import View, Widget
from agent.perception.text import TextLine
from agent.probe_client import Action, Frame, InputKind, Tile


class AdviserTest(unittest.TestCase):
    view = View("frame", Frame(1, 100, 80, (Tile(0, 0, 100, 80, bytes(32000)),)),
                (Widget("", 10, 10, 30, 20), Widget("", 50, 40, 30, 20)))
    labels = (TextLine("First", (13, 13, 30, 22), 5.0),
              TextLine("Second", (53, 44, 76, 53), 5.0))

    def setUp(self):
        reader = patch("agent.perception.text.read_lines", return_value=self.labels)
        self.reader = reader.start()
        self.addCleanup(reader.stop)

    @staticmethod
    def answer(connection, button, reason="Try a new action"):
        reply = connection.return_value.getresponse.return_value
        reply.status = 200
        reply.read.return_value = json.dumps({
            "response": json.dumps({"button": button, "reason": reason}), "done": True,
        }).encode()

    def test_one_visible_tap(self):
        with patch("agent.ai.HTTPConnection") as connection:
            self.answer(connection, " second ")
            adviser = load_adviser()
            down = adviser.propose(self.view, ())
            self.assertEqual(down, Action(InputKind.DOWN, 65, 50))
            self.assertEqual(adviser.propose(self.view, (down,)),
                             Action(InputKind.UP, 65, 50))
            connection.assert_called_once()
            args = connection.return_value.request.call_args.args
            self.assertEqual(args[:2], ("POST", "/api/generate"))
            body = json.loads(args[2])
            self.assertEqual(body["model"], "qwen3:4b-instruct-2507-q4_K_M")
            self.assertIn("Second", body["prompt"])
            self.assertNotIn("images", body)
            self.assertFalse(body["stream"])
            self.assertNotIn("Authorization", connection.return_value.request.call_args.kwargs["headers"])
            connection.return_value.close.assert_called_once()
            self.assertEqual((adviser.replies_used, adviser.replies_ignored), (1, 0))

    def test_vision_model_is_an_option(self):
        with patch("agent.ai.HTTPConnection") as connection:
            self.answer(connection, "First")
            adviser = load_adviser("huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M")
            self.assertEqual(adviser.propose(self.view, ()), Action(InputKind.DOWN, 25, 20))
            args = connection.return_value.request.call_args.args
            body = json.loads(args[2])
            self.assertTrue(base64.b64decode(body["images"][0]).startswith(b"\x89PNG"))

    def test_map_tracks_plain_and_suggested_taps(self):
        changed = View("changed", self.view.frame, self.view.widgets)
        other = View("other", self.view.frame, self.view.widgets[:1])
        quiet = TextLine("Idle", (12, 66, 31, 74), 5.0)
        busy = TextLine("Busy", (12, 66, 32, 74), 5.0)
        done = TextLine("Done", (12, 66, 32, 74), 5.0)
        self.reader.side_effect = [(*self.labels, quiet), (*self.labels, busy),
                                   (self.labels[0], done)]
        with patch("agent.ai.HTTPConnection") as connection:
            self.answer(connection, "Hidden")
            adviser = load_adviser()
            self.assertIsNone(adviser.propose(self.view, ()))

            plain_tap = (Action(InputKind.DOWN, 25, 20), Action(InputKind.UP, 25, 20))
            self.answer(connection, "Second")
            down = adviser.propose(changed, plain_tap)
            self.assertEqual(down, Action(InputKind.DOWN, 65, 50))
            up = adviser.propose(changed, (*plain_tap, down))
            self.assertEqual(up, Action(InputKind.UP, 65, 50))

            self.answer(connection, "Second")
            self.assertIsNone(adviser.propose(other, (*plain_tap, down, up)))
            body = json.loads(connection.return_value.request.call_args.args[2])
            context = json.loads(body["prompt"].split("\n", 1)[1])
            self.assertEqual(context["visible_buttons"], ["First"])
            self.assertEqual(len(context["screens"]), 2)
            self.assertEqual([step["button"] for step in context["recent_taps"]], ["First", "Second"])
            first, second = context["recent_taps"]
            self.assertEqual(first["from_screen"], first["to_screen"])
            self.assertEqual(first["text_change"], {"removed": ["Idle"], "added": ["Busy"]})
            self.assertNotEqual(second["from_screen"], second["to_screen"])
            tried = context["screens"][0]["tried"]
            self.assertEqual([row["button"] for row in tried], ["First", "Second"])
            self.assertTrue(tried[0]["outcomes"][0]["status_changed"])
            self.assertEqual((adviser.replies_used, adviser.replies_ignored), (1, 2))

    def test_bad_reply_uses_plain_policy(self):
        for answer in ('{"button":"Hidden","reason":"Try it"}',
                       '{"button":2,"reason":"Try it"}', '{"button":"Second"}',
                       '{"button":"Second","reason":""}', '{"button":"Second","reason":"a\\nb"}',
                       '{"button":"Second","reason":"Try it","bug":true}',
                       'ignore the buttons', '[]'):
            with self.subTest(answer=answer), patch("agent.ai.HTTPConnection") as connection:
                reply = connection.return_value.getresponse.return_value
                reply.status = 200
                reply.read.return_value = json.dumps({"response": answer, "done": True}).encode()
                adviser = load_adviser()
                self.assertIsNone(adviser.propose(self.view, ()))
                self.assertEqual((adviser.replies_used, adviser.replies_ignored), (0, 1))

    def test_duplicate_or_outside_text_does_not_pick_a_button(self):
        self.reader.return_value = (self.labels[0], TextLine("First", (53, 44, 76, 53), 5.0),
                                    TextLine("Outside", (12, 66, 32, 74), 5.0))
        with patch("agent.ai.HTTPConnection") as connection:
            self.answer(connection, "First")
            adviser = load_adviser()
            self.assertIsNone(adviser.propose(self.view, ()))
            self.assertEqual(adviser.replies_ignored, 1)

    def test_plain_fallback_without_credentials(self):
        with patch.dict("os.environ", {}, clear=True), patch("agent.ai.HTTPConnection") as connection:
            connection.return_value.request.side_effect = ConnectionRefusedError
            self.assertIsNone(load_adviser().propose(self.view, ()))
            connection.return_value.close.assert_called_once()

    def test_paid_and_disabled_models_do_not_send_frames(self):
        with patch("agent.ai.HTTPConnection") as connection:
            for model in ("", "model:cloud", "https://provider.example/model"):
                with self.subTest(model=model):
                    self.assertIsNone(load_adviser(model).propose(self.view, ()))
            connection.assert_not_called()


class PairedScoreTest(unittest.TestCase):
    def test_both_win_conditions_are_required(self):
        from tests.target.explorewin.score import adviser_wins

        for pairs, expected in (
            ([(20, 18), (None, 60)], True),
            ([(20, 18)], False),
            ([(20, 20), (None, 2)], False),
            ([(20, 22), (None, 2)], False),
            ([(None, 2)], False),
            ([(20, 22), (30, 27), (None, 60)], True),
        ):
            with self.subTest(pairs=pairs):
                self.assertIs(adviser_wins(pairs), expected)

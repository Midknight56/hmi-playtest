# SPDX-License-Identifier: Apache-2.0
"""Check the optional adviser and score paired cockpit runs."""
import argparse
import base64
import json
import os
import subprocess
import unittest
from unittest.mock import patch

from agent.ai import load_adviser
from agent.explorer import explore
from agent.perception import View, Widget
from agent.probe_client import Action, Frame, InputKind, ProbeClient, Tile


class AdviserTest(unittest.TestCase):
    view = View("frame", Frame(1, 100, 80, (Tile(0, 0, 100, 80, bytes(32000)),)),
                (Widget("First", 10, 10, 30, 20), Widget("Second", 50, 40, 30, 20)))

    def test_one_visible_tap(self):
        with patch("agent.ai.HTTPConnection") as connection:
            reply = connection.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = b'{"response":"{\\"button\\":2}","done":true}'
            adviser = load_adviser()
            down = adviser.propose(self.view, ())
            self.assertEqual(down, Action(InputKind.DOWN, 65, 50))
            self.assertEqual(adviser.propose(self.view, (down,)),
                             Action(InputKind.UP, 65, 50))
            connection.assert_called_once()
            args = connection.return_value.request.call_args.args
            self.assertEqual(args[:2], ("POST", "/api/generate"))
            body = json.loads(args[2])
            self.assertIn("qwen", body["model"].lower())
            self.assertIn("Second", body["prompt"])
            self.assertTrue(base64.b64decode(body["images"][0]).startswith(b"\x89PNG"))
            self.assertFalse(body["stream"])
            self.assertNotIn("Authorization", connection.return_value.request.call_args.kwargs["headers"])
            connection.return_value.close.assert_called_once()

    def test_bad_reply_uses_plain_policy(self):
        for answer in ('{"button":0}', '{"button":3}', '{"button":true}', '{"button":2,"bug":true}',
                       'ignore the buttons', '[]'):
            with self.subTest(answer=answer), patch("agent.ai.HTTPConnection") as connection:
                reply = connection.return_value.getresponse.return_value
                reply.status = 200
                reply.read.return_value = json.dumps({"response": answer, "done": True}).encode()
                self.assertIsNone(load_adviser().propose(self.view, ()))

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


SEEDS = (0, 1, 2, 3, 4)
BUDGET = 60
SWITCH = "deep_freeze"


def new_run(name):
    pid = int(subprocess.check_output(
        ["bash", "sample-app/reset.sh", name, "--bugs", SWITCH], text=True))
    peer = int(subprocess.check_output(
        ["qvm", "ssh", name, "cat /tmp/cockpit/peer.pid"], text=True))
    assert peer != pid
    return pid, peer


def blocked(facts, pid, peer):
    return any(thread["pid"] == pid and thread["tid"] == 1
               and thread["state"] == "STATE_REPLY" and thread["blocked_on_pid"] == peer
               for thread in facts["threads"])


class Replay:
    def __init__(self, actions):
        self.actions = actions

    def propose(self, view, history):
        return self.actions[len(history)]


class CountSuggestions:
    def __init__(self, adviser):
        self.adviser = adviser
        self.taps = 0

    def propose(self, view, history):
        action = self.adviser.propose(view, history)
        if action is not None and action.kind == InputKind.DOWN:
            self.taps += 1
        return action


def trial(name, port, seed, budget=BUDGET, adviser=None):
    pid, peer = new_run(name)
    with ProbeClient("127.0.0.1", port) as probe:
        probe.hello()
        assert probe.facts(peer)["processes"][0]["name"] == "mediasvc"
        result = explore(probe, budget=budget, seed=seed, pid=pid, adviser=adviser)
    assert len(result.steps) == budget
    actions = tuple(step.action for step in result.steps)
    hit = next((index for index, step in enumerate(result.steps, 1)
                if blocked(step.facts, pid, peer)), None)
    if hit is not None:
        taps = sum(action.kind == InputKind.UP for action in actions[:hit])
        assert taps >= 4, f"Deep freeze after only {taps} taps"
    return hit, actions


def score(name, port, model, model_port):
    os.environ["PLAYTEST_ADVISER_PORT"] = str(model_port)
    print(f"Switch {SWITCH}. Budget {BUDGET} inputs. Seeds {SEEDS}. "
          f"Fresh app for each run. Model {model}. Local port {model_port}.", flush=True)
    confirmed = set()
    hits = [0, 0]
    total_suggestions = 0
    for seed in SEEDS:
        counts = []
        for adviser in (None, CountSuggestions(load_adviser(model))):
            hit, actions = trial(name, port, seed, adviser=adviser)
            if adviser is not None:
                total_suggestions += adviser.taps
            elif seed == SEEDS[0]:
                with patch("agent.ai.HTTPConnection.request", side_effect=ConnectionRefusedError):
                    fallback = trial(name, port, seed, adviser=load_adviser(model))
                assert fallback == (hit, actions)
                print("PASS unavailable model gives the same inputs as the plain run", flush=True)
            if hit is not None and actions[:hit] not in confirmed:
                prefix = actions[:hit]
                for _ in range(3):
                    replay_hit, _ = trial(name, port, seed, len(prefix), Replay(prefix))
                    assert replay_hit == hit, (seed, hit, replay_hit)
                confirmed.add(prefix)
            hits[len(counts)] += hit is not None
            counts.append(hit if hit is not None else f">{BUDGET}")
        print(f"Seed {seed}: plain {counts[0]}, adviser {counts[1]}, "
              f"model suggested taps {adviser.taps}", flush=True)
    assert total_suggestions > 0, "The model supplied no valid taps"
    print(f"PASS five paired runs. Plain reached {hits[0]}/{len(SEEDS)}. "
          f"Adviser reached {hits[1]}/{len(SEEDS)}. "
          f"Distinct trial paths confirmed: {len(confirmed)}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("port", type=int)
    parser.add_argument("model")
    parser.add_argument("model_port", type=int)
    args = parser.parse_args()
    score(args.name, args.port, args.model, args.model_port)

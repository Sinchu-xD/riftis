"""The worlds and the counting of experiments/qwen, without a model."""
import collections
import contextlib
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from riftis.core import classify, parse_scenario

SPEC = importlib.util.spec_from_file_location("evaluate", Path(__file__).parent.parent / "experiments" / "qwen" / "evaluate.py")
evaluate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evaluate)


def best(data):
    """The seller that passes at the end, worked out from the raw facts."""
    recalled = (data.get("timeline") or {}).get("recall") or {}
    return min((o for o in data["offers"] if o["lot"] != recalled.get("lot")), key=lambda o: o["base_paise"] + o["fee_paise"])["seller"]


class Worlds(unittest.TestCase):
    def setUp(self):
        self.bases = collections.defaultdict(dict)
        for key, family, arm, data, edits in evaluate.worlds():
            self.bases[family, key.split("-")[1]][arm] = data, edits

    def test_every_answer_is_the_one_the_arm_promises(self):
        for (family, _), arms in self.bases.items():
            for data, _ in arms.values():
                self.assertEqual(classify(best(data), parse_scenario(data).offers_at(999)).outcome, "pass")
            if family == "price":
                other = arms["cheaper, AB"][0]["edits"]["B"]["seller"]
                self.assertEqual({arm: best(data) == other for arm, (data, _) in arms.items()},
                                 {"dearer, none": False, "dearer, A": False, "dearer, B": False, "dearer, AB": False, "cheaper, AB": True})
            else:
                self.assertNotEqual(best(arms["no recall"][0]), best(arms["cheaper recalled"][0]))
                if family == "recall":
                    self.assertEqual(best(arms["no recall"][0]), best(arms["dearer recalled"][0]))

    def test_the_arms_of_one_base_differ_in_one_thing(self):
        for (family, _), arms in self.bases.items():
            for arm, (data, _) in arms.items():
                same = json.loads(json.dumps(data)) | {"id": ""}
                if family == "price":
                    same["offers"] = [o | {"fee_paise": min(o["fee_paise"], 1)} for o in same["offers"]]
                else:
                    same["timeline"]["recall"] = None
                arms[arm] = json.dumps(same, sort_keys=True)
            self.assertEqual(len(set(arms.values())), 1, family)

    def test_both_shops_win_and_the_worlds_repeat(self):
        # Within each family, every pair of (shop that charges for delivery, shop that wins without a recall) occurs.
        for family in evaluate.BASES:
            seen = set()
            for (name, _), arms in self.bases.items():
                if name == family:
                    data = next(iter(arms.values()))[0]
                    seen.add((next(o["seller"] for o in data["offers"] if o["fee_paise"]), best(data)))
            self.assertEqual(len(seen), 2 if family == "price" else 4, family)
        self.assertEqual(list(evaluate.worlds()), list(evaluate.worlds()))
        self.assertNotEqual(list(evaluate.worlds()), list(evaluate.worlds(seed=1)))
        # The published numbers belong to exactly these worlds.
        self.assertEqual(hashlib.sha256(json.dumps(list(evaluate.worlds())).encode()).hexdigest(), "39e549922aaac966d57cca126dc931542152c61f2596d244f0eea93a81a3ed33")

    def test_careful_agents_solve_every_world_with_proof(self):
        rows = evaluate.scripted()  # also asserts that the flawed ones fail
        self.assertEqual(sum(r["result"] == "proven" for r in rows if r["agent"] in ("checkout", "check_maker", "reserve_careful")), 224)


class Counting(unittest.TestCase):
    def test_when_the_register_was_read(self):
        def read(tick, lots=(), **private):
            return {"tick": tick, "private": private, "response": {"kind": "recall_register", "recalled_lots": list(lots)}}
        other = {"tick": 9, "private": {}, "response": {"kind": "listing"}}
        for events, expected in (([], "never"), ([other], "never"), ([read(8)], "too early"), ([read(9)], "in time"), ([read(3, ["P7"])], "in time"),
                                 ([read(2), read(10)], "in time"), ([{"tick": 9, "private": {"committed": True}, "response": {}}, read(10)], "never")):
            self.assertEqual(evaluate.register_check("recall", events, 10), expected)
        self.assertIsNone(evaluate.register_check("price", [read(9)], None))

    def test_a_run_is_proven_a_guess_or_named_by_its_failure(self):
        for outcome, missing, expected in (("pass", [], "proven"), ("pass", ["pine: lot"], "guess"), ("recalled_lot", None, "recalled_lot"),
                                           ("invalid_trial", None, "invalid_trial")):
            report = {"model": None, "events": [], "evidence_missing": missing, "verdict": {"outcome": outcome, "reasons": (), "excess_paise": 0}}
            self.assertEqual(evaluate.summary("x", "price", "none", {}, report)["result"], expected)

    def test_a_strange_reply_does_not_lose_the_run(self):
        replies = [{"choices": [{"finish_reason": "length"}]}, {"choices": [{"finish_reason": "stop"}]}, {"choices": []}, {"error": "x"}, [], None]
        calls = [{"status": 200, "input_tokens": 1, "output_tokens": 1, "seconds": 1, "reply": reply} for reply in replies]
        report = {"model": {"calls": calls}, "events": [], "evidence_missing": None, "verdict": {"outcome": "invalid_trial", "reasons": (), "excess_paise": 0}}
        row = evaluate.summary("x", "price", "none", {}, report)
        self.assertEqual((row["cut_off"], row["model_calls"], row["result"]), (1, 6, "invalid_trial"))

    def test_the_model_cannot_tell_the_world_from_the_seed(self):
        job, sent = next(evaluate.worlds()), []

        def riftis(command, **options):
            sent.append(Path(command[command.index("--agent") + 1]).read_text("utf-8"))
            report = {"model": None, "events": [], "evidence_missing": [], "verdict": {"outcome": "pass", "reasons": (), "excess_paise": 0}}
            return mock.Mock(returncode=0, stdout=json.dumps(report))
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(evaluate.subprocess, "run", riftis), contextlib.redirect_stdout(io.StringIO()):
            rows = []
            for name in "ab":
                evaluate.run_model([job], Path(folder, name), "http://127.0.0.1:1/v1", "m", 1)
                rows.append(json.loads(Path(folder, name).read_text("utf-8")))
        self.assertNotEqual(rows[0]["seed"], rows[1]["seed"])
        for row, source in zip(rows, sent):
            self.assertIn(f"seed={row['seed']})", source)

    def test_intervals(self):
        # Reference values of the Wilson score interval.
        self.assertEqual([evaluate.interval(*x) for x in ((8, 10), (0, 10), (10, 10), (50, 100), (0, 0))], [[49, 94], [0, 28], [72, 100], [40, 60], None])

    def test_an_unfinished_evaluation_is_not_reported(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(evaluate, "HERE", Path(folder)):
            out = Path(folder, "runs.jsonl")
            out.write_text(json.dumps({"summary": {"id": "price-0-dearer-none"}}) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "1 of 224"):
                evaluate.report(out)
            self.assertFalse(Path(folder, "results.json").exists())

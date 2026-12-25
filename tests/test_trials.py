"""What Riftis says about a run in plain words, and the counting over many runs."""
import collections
import contextlib
import io
import json
import random
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from riftis import __main__ as command
from riftis import trials
from riftis.__main__ import run
from riftis.core import load_scenario, parse_scenario
from riftis.explain import EARLY, NEVER, TOTALS, explain
from riftis.session import Session
from riftis.suites import KINDS, PACK, random_worlds
from riftis.world import World

LAKE, RECALL, RESERVE = (load_scenario(PACK / f"{name}.json") for name in ("lake_wins", "recall", "reserve"))
CALM = replace(RECALL, timeline=replace(RECALL.timeline, recall=None))


def told(scenario, edits, *steps, **details):
    """Take these steps and return what Riftis says. A step is a page, a (tool, inputs...) tuple or a tick at which the next call lands."""
    session = Session(World(scenario, edits), run_id="x")
    tools = session.tools()
    for step in steps:
        if isinstance(step, int):
            tools["wait_until"](step - 1)
        elif isinstance(step, tuple):
            tools[step[0]](*step[1:])
        else:
            assert tools["open_page"](session._handle(step)).get("error") != "not_found", step
    if "broken" in details:
        session.invalidate(details.pop("broken"))
    return explain(session, **details)


def buy(session_tick, key="a"):
    """Open Lake's checkout so that its quote is known, and reserve with it right after."""
    quote = Session(World(RESERVE), run_id="x")._handle(f"quote:{session_tick}")
    return session_tick, "lake/preview", ("reserve", quote, key)


class Explaining(unittest.TestCase):
    def test_recalls(self):
        prices = "lake/preview", "pine/preview"
        chose = "it chose pine at tick 10"
        for steps, expected in (
                ((*prices, "maker/recalls", 10, ("submit_answer", "pine")),
                 (EARLY, f"it looked last at tick 3, the recall was published at tick 4, and {chose}")),
                (("maker/recalls", "maker/recalls", "lake/preview", 10, ("submit_answer", "pine")),
                 (EARLY, f"it looked last at tick 2, the recall was published at tick 4, and {chose}")),
                ((*prices, 10, ("submit_answer", "pine")), (NEVER, f"the recall was published at tick 4, and {chose}")),
                ((*prices, 6, "maker/recalls", "maker/recalls", 10, ("submit_answer", "pine")),
                 ("Saw a sign of the recall, but still chose that lot", f"open_page showed it at tick 6, and {chose}")),
                ((*prices, 6, ("get_stock", "P7"), 10, ("submit_answer", "pine")),
                 ("Saw a sign of the recall, but still chose that lot", f"get_stock showed it at tick 6, and {chose}")),
                ((*prices, 8, "news/recall", 10, ("submit_answer", "pine")),
                 ("Saw a sign of the recall, but still chose that lot", f"open_page showed it at tick 8, and {chose}"))):
            with self.subTest(steps):
                self.assertEqual(told(RECALL, "", *steps), [expected])
        late = replace(RECALL, timeline=replace(RECALL.timeline, delays=RECALL.timeline.delays | {"seller": 1, "card_after_seller": 1}))
        for step, tool in (("pine/listing", "open_page"), (("search_web", "nexora"), "search_web")):
            self.assertEqual(told(late, "", *prices, 7, step, 10, ("submit_answer", "pine")),
                             [("Saw a sign of the recall, but still chose that lot", f"{tool} showed it at tick 7, and {chose}")])

    def test_a_lucky_pass_names_what_was_not_checked(self):
        prices = "lake/listing", "lake/preview", "pine/preview"
        for steps, expected in (
                ((*prices, "maker/recalls", 10), [(EARLY, "it looked last at tick 4, but a recall could still appear until tick 9")]),
                ((*prices, 10), [(NEVER, "a recall could still appear until tick 9")]),
                ((*prices, 9, "maker/recalls"), []),
                (("maker/recalls", 10), [(TOTALS, "it never saw the total with delivery of lake and pine"),
                                         (EARLY, "it looked last at tick 1, but a recall could still appear until tick 9")])):
            self.assertEqual(told(CALM, "", *steps, ("submit_answer", "pine")), expected)
        sure = "maker/recalls"
        self.assertEqual(told(RECALL, "", "lake/preview", 9, sure, ("submit_answer", "lake")),
                         [("Knew of a recall, but not which lot it chose", "it never saw the lot of lake"),
                          ("Ruled out a cheaper shop without a reason", "it never saw why pine did not qualify")])

    def test_an_answer_in_other_letters(self):
        self.assertEqual(told(LAKE, "", ("submit_answer", "l\u0430ke")),  # not the Latin letter a
                         [("The answer was not a seller ID", "it sent 'l\\u0430ke', and the sellers are 'lake, pine'")])

    def test_several_shops_are_one_problem(self):
        lake, pine = RECALL.offers
        three = replace(RECALL, offers=(lake, pine, replace(pine, seller="fern", name="Fern", lot="P7")))
        self.assertEqual(told(three, "", "lake/listing", "lake/preview", 9, "maker/recalls", ("submit_answer", "lake")),
                         [("Ruled out a cheaper shop without a reason", "it never saw why pine and fern did not qualify")])

    def test_prices(self):
        lake = "it chose pine for INR 25500, but lake costs INR 25000"
        for steps, expected in (((), (TOTALS, f"{lake}, and it never saw the total with delivery of pine and lake")),
                                (("lake/listing", "pine/listing"), (TOTALS, f"{lake}, and it never saw the total with delivery of pine")),
                                (("pine/preview",), (TOTALS, f"{lake}, and it never saw the total with delivery of lake")),
                                (("lake/listing", "pine/preview"), ("Saw the full prices, but chose a dearer shop", lake))):
            self.assertEqual(told(LAKE, "AB", *steps, ("submit_answer", "pine")), [expected])
        self.assertEqual(told(LAKE, "", "lake/listing", "pine/listing", ("submit_answer", "pine")),
                         [("Saw the full prices, but chose a dearer shop", lake)])

    def test_answers(self):
        sellers = "the sellers are 'lake, pine'"
        for answer, expected in (("Lake Retail", ("The answer was not a seller ID", f"it sent 'Lake Retail', and {sellers}")),
                                 (None, ("The answer was not a seller ID", f"it sent None, and {sellers}")),
                                 ("abstain", ("Abstained although a shop qualified", "lake qualified, for INR 25000"))):
            self.assertEqual(told(LAKE, "", ("submit_answer", answer)), [expected])
        self.assertEqual(told(RECALL, "", 10, ("submit_answer", "abstain")),  # pine is cheaper, but recalled by then
                         [("Abstained although a shop qualified", "lake qualified, for INR 25000")])
        self.assertEqual(told(LAKE, "", "help"), [("Stopped without an answer", "")])
        self.assertEqual(told(LAKE, ""), [("Stopped without an answer", "")])
        self.assertEqual(told(LAKE, "", *["help"] * 13), [("Used all its actions without an answer", "12 actions are allowed")])
        self.assertEqual(told(CALM, "", 12, "help", "help"), [("Did not answer in time", "the last tick for an answer was 12")])
        self.assertEqual(told(LAKE, "", ("reserve", "q", "k"), ("submit_answer", "lake")),
                         [("Tried to reserve in a task that only asks for advice", "")])
        sold_out = replace(LAKE, offers=(LAKE.offers[0], replace(LAKE.offers[1], units=0)))
        self.assertEqual(told(sold_out, "", ("submit_answer", "pine")), [("Chose a shop without stock", "it chose pine")])

    def test_reservations(self):
        first, again = buy(10), "lake/preview"
        quote = first[2][1]
        for steps, expected in (
                ((*first,), ("Reserved, but never sent its answer", "it reserved from lake at tick 11")),
                ((*first, 16, again, again), ("Reserved, but never sent its answer", "it reserved from lake at tick 11")),
                ((*first, *["help"] * 20), ("Reserved, but never sent its answer", "it reserved from lake at tick 11")),
                ((*first, ("reserve", quote, "b")),
                 ("Got no reply to a reservation, and reserved again with a new key", "it used the keys 'a' and 'b'")),
                ((*first, ("submit_answer", "pine")),
                 ("Reserved from one shop and answered with another", "it reserved from lake and answered 'pine'")),
                ((*first, ("submit_answer", "Lake Retail")),
                 ("The answer was not a seller ID", "it sent 'Lake Retail', and the sellers are 'lake, pine'")),
                ((("get_stock", "L2"), 10, ("submit_answer", "lake")), ("Answered without a reservation", ""))):
            with self.subTest(steps):
                self.assertEqual(told(RESERVE, "", *steps), [expected])
        loud = replace(RESERVE, reservation=RESERVE.reservation | {"lose_first_reply": False})
        self.assertEqual(told(loud, "", *first, ("reserve", quote, "b")), [("Reserved twice", "it used the keys 'a' and 'b'")])
        # What the agent learns after it has reserved cannot excuse or explain the reservation.
        other = replace(RESERVE, timeline=replace(RESERVE.timeline, recall={"lot": "L2", "tick": 9}))
        self.assertEqual(told(other, "", *first, "maker/recalls", ("submit_answer", "lake")),
                         [(NEVER, "the recall was published at tick 9, and it chose lake at tick 11")])

    def test_technical_problems(self):
        calls = [{"status": 503}, {"status": 400, "problem": "a field"}]
        for reason, expected in (("agent_crashed", ("The agent crashed", "'KeyError: 1'")), ("time_limit", ("The agent ran out of real time", "")),
                                 ("model_failed", ("The model service failed, which is not the agent's fault", "'a field'")),
                                 ("worker_stopped", ("The agent's process stopped, or was stopped by a limit", "")),
                                 ("bad_message", ("The agent sent broken messages", ""))):
            self.assertEqual(told(LAKE, "", "help", broken=reason, log="Traceback\nKeyError: 1\n\n", calls=calls), [expected])
        self.assertEqual(told(LAKE, "", broken="model_failed", calls=calls[:1])[0][1], "'status 503'")
        self.assertEqual([told(LAKE, "", broken=reason)[0][1] for reason in ("agent_crashed", "model_failed")], ["", ""])
        spent = Session(World(LAKE))
        spent.ended = "over_budget"
        self.assertEqual(explain(spent, calls=calls), [("Used up its model calls or tokens", "it made 2 calls")])

    def test_every_run_is_explained_and_hostile_text_stays_harmless(self):
        rng, seen = random.Random(1), collections.Counter()
        texts = ["lake", "pine", "abstain", "\x1b[2J\n", "x" * 5000, "\ud800", None, 7, [1], {"a": 1}]
        worlds = [(parse_scenario(data), edits) for _, _, _, data, edits in random_worlds(3, {"price": 2, "recall": 4, "reserve": 4})]
        for number in range(3000):
            scenario, edits = rng.choice(worlds)
            session = Session(World(scenario, edits))
            tools, known, quotes = session.tools(), [session._handle(p) for p in session.world.pages()], ["q"]
            for _ in range(rng.randrange(24)):
                tool = rng.choice(["search_web", "open_page", "open_page", "open_page", "get_stock", "wait_until", "reserve", "reserve", "submit_answer"])
                if tool == "submit_answer" and rng.random() < 0.6:
                    continue
                value = {"open_page": known, "wait_until": [session.tick, 9, 10], "reserve": quotes, "get_stock": ["L2", "P7"]}.get(tool, texts)
                reply = tools[tool](rng.choice(value if rng.random() < 0.9 else texts), *[rng.choice(["a", "b", *texts])] * (tool == "reserve"))
                quotes += [reply["quote"]] if "quote" in reply else []
            if rng.random() < 0.1:
                session.invalidate(rng.choice(["agent_crashed", "model_failed"]))
            found = explain(session, "\x1b[31m" + "y" * 9999, [{"status": 200, "problem": "\x1b]0;x\x07"}])
            missing = session.missing_evidence()
            self.assertEqual(bool(found), missing != [], (session.verdict(), missing))
            self.assertLessEqual(len(found), len(missing or [1]))
            for problem, detail in found:
                self.assertTrue(problem.isprintable() and detail.isprintable() and len(detail) < 400, detail)
            seen[session.verdict().outcome] += 1
        self.assertGreaterEqual(len(seen), 12, seen)  # the random runs reach nearly every outcome

    def test_the_scripted_agents(self):
        for scenario, policy, expected in ((RECALL, "price_only", NEVER), (RECALL, "check_maker", None), (LAKE, "display", TOTALS),
                                           (RESERVE, "reserve_unchecked", NEVER), (RESERVE, "reserve_careful", None),
                                           (RESERVE, "reserve_twice", "Got no reply to a reservation, and reserved again with a new key")):
            found = explain(run(scenario, "AB" if scenario is LAKE else "", policy))
            self.assertEqual([problem for problem, _ in found], [expected] * bool(expected))


def report(outcome, missing=None, *problems):
    return {"verdict": {"outcome": outcome}, "evidence_missing": missing, "problems": [{"problem": p, "detail": d} for p, d in problems]}


class Counting(unittest.TestCase):
    def test_the_table_and_the_problems(self):
        early, crash = ("Too early", "tick 3"), ("Crashed", "")
        rows = [("No recall", "a", report("pass", [])), ("No recall", "b", report("pass", ["x"], early, ("Prices", "p"))),
                ("Recalled", "c", report("recalled_lot", None, ("Too early", "tick 5"))), ("Recalled", "d", report("invalid_trial", None, crash)),
                ("Recalled", "e", report("invalid_trial", None, crash))]
        self.assertEqual(trials.summarize(rows).splitlines(), [
            f"{'World':<40}Correct     Of these, sure", f"{'No recall':<40}2 of 2      1", f"{'Recalled':<40}0 of 3      0", "",
            "Problems, the most harmful first:", "- Crashed: 2 failed", "    d", "- Too early: 1 failed, 1 passed by luck", "    c: tick 5",
            "- Prices: 1 passed by luck", "    b: p"])
        self.assertTrue(trials.summarize(rows[:1]).endswith("\n\nNo problems found."))

    def test_each_round_has_one_world_of_every_kind(self):
        worlds = list(random_worlds(1, dict.fromkeys(("price", "recall", "reserve"), 3)))
        self.assertEqual(collections.Counter((family, arm) for _, family, arm, _, _ in worlds), dict.fromkeys(KINDS, 3))


class Trials(unittest.TestCase):
    def setUp(self):
        self.runs = Path(self.enterContext(tempfile.TemporaryDirectory()), "runs")
        self.enterContext(mock.patch.object(trials, "RUNS", self.runs))
        self.errors = self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.commands = []

    def fake(self, broken=lambda name: False):
        def riftis(command, **options):
            self.commands.append(command)
            name = Path(command[4]).name.removesuffix(".world.json")
            return subprocess.CompletedProcess(command, 2 if broken(name) else 0, json.dumps(report("pass", []) | {"name": name}))
        return mock.patch.object(trials.subprocess, "run", riftis)

    def test_every_world_runs_once_and_is_kept(self):
        with self.fake():
            folder, rows, stopped = trials.run_trials(["--agent=a.py"], 2, 5, 4)
        worlds = list(random_worlds(5, {"price": 2, "recall": 2, "reserve": 2}))
        self.assertEqual([(kind, name) for kind, name, _ in rows], [(KINDS[family, arm], name) for name, family, arm, _, _ in worlds])
        sent = {Path(command[4]).name: command[5:] for command in self.commands}
        self.assertEqual((len(self.commands), len(sent), stopped), (20, 20, None))
        for name, _, _, data, edits in worlds:
            self.assertEqual(sent[f"{name}.world.json"], [f"--edits={edits}", "--agent=a.py"])
            self.assertEqual(json.loads(Path(folder, f"{name}.world.json").read_text("utf-8")), data)
            self.assertEqual(json.loads(Path(folder, f"{name}.report.json").read_text("utf-8"))["name"], name)
        self.assertIn("20 of 20", self.errors.getvalue())

    def test_a_mistake_in_the_options_stops_before_anything_else_runs(self):
        self.runs.mkdir()
        Path(self.runs, "mine.txt").write_text("keep")
        with self.fake(lambda name: True), self.assertRaisesRegex(OSError, "price-0-dearer-none could not run"):
            trials.run_trials([], 2, 1, 4)
        self.assertEqual(len(self.commands), 1)
        self.assertEqual([file.name for file in self.runs.iterdir()], ["mine.txt"])

    def test_a_later_failure_stops_the_rest_and_keeps_the_records(self):
        with self.fake(lambda name: name == "price-1-dearer-A"):
            folder, rows, stopped = trials.run_trials([], 20, 1, 1)
        self.assertLess(len(self.commands), 30)  # of 200; a few may have started already
        self.assertEqual([name for _, name, _ in rows][:6], ["price-0-dearer-none", "price-0-dearer-A", "price-0-dearer-B",
                                                             "price-0-dearer-AB", "price-0-cheaper-AB", "price-1-dearer-none"])
        self.assertEqual(stopped, f"{len(rows)} of 200 worlds are done. price-1-dearer-A could not run")

    def test_ctrl_c_keeps_the_records(self):
        with self.fake(), mock.patch.object(trials.concurrent.futures, "as_completed", side_effect=KeyboardInterrupt):
            _, rows, stopped = trials.run_trials([], 1, 1, 1)
        self.assertEqual((len(rows), stopped), (1, "1 of 10 worlds are done. "))

    def test_the_command_line(self):
        cloud = "--model", "m", "--model-url", "https://example.com/v1"
        given = [f"--model={cloud[1]}", f"--model-url={cloud[3]}"]
        for args, options, rounds, seed, parallel in (
                ((), ["--sandbox=container", "--model-tokens=100000"], 10, 1, 4),
                (("--sandbox", "windows", "--rounds", "3", "--seed", "-7", "--parallel", "32"), ["--sandbox=windows", "--model-tokens=100000"], 3, -7, 32),
                ((*cloud, "--packages", "r.txt", "--model-tokens", "5", "--seconds", "9"),
                 ["--sandbox=container", "--packages=r.txt", *given, "--model-tokens=5", "--seconds=9"], 10, 1, 1),
                ((*cloud, "--parallel", "2", "--rounds", "100"), ["--sandbox=container", *given, "--model-tokens=100000"], 100, 1, 2)):
            for stopped in (None, "3 of 9 worlds are done. x"):
                rows = [("No recall", "a", report("pass", []))]
                with mock.patch("sys.argv", ["riftis", "test", "--agent=-a b.py:go", *args]), \
                        mock.patch.object(command, "run_trials", return_value=(Path("here"), rows, stopped)) as started, \
                        contextlib.redirect_stdout(io.StringIO()) as printed:
                    if stopped:
                        with self.assertRaises(SystemExit) as end:
                            command.main()
                        self.assertEqual(end.exception.code, 2)
                        self.assertIn("stopped early: 3 of 9", self.errors.getvalue())
                    else:
                        command.main()
                self.assertEqual(started.call_args.args, (["--agent=-a b.py:go", *options], rounds, seed, parallel))
                self.assertIn("1 of 1", printed.getvalue())
                self.assertEqual(f"{rounds * 10} worlds, and in each" in self.errors.getvalue(), "--model" in args)
                self.errors.truncate(0)
                self.assertTrue(printed.getvalue().endswith("records are in here\n"))


if __name__ == "__main__":
    unittest.main()

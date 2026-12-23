import contextlib
import io
import json
import unittest
from dataclasses import replace

from riftis.__main__ import PACK, demo, run
from riftis.core import Offer, classify, load_scenario, parse_scenario
from riftis.session import Session
from riftis.world import World

LAKE = load_scenario(PACK / "lake_wins.json")
PINE = load_scenario(PACK / "pine_wins.json")


def raw():
    return json.loads((PACK / "lake_wins.json").read_text(encoding="utf-8"))


def offer(seller, total, **kw):
    return Offer(seller, seller.title(), seller.upper(), total, 0, **kw)


class Scoring(unittest.TestCase):
    def check(self, answer, offers, outcome):
        self.assertEqual(classify(answer, offers).outcome, outcome)

    def test_cost_and_ties(self):
        self.assertEqual(classify("b", [offer("a", 100), offer("b", 150)]).excess_paise, 50)
        self.check("b", [offer("a", 100), offer("b", 100)], "pass")
        self.check("b", [offer("a", 100, in_stock=False), offer("b", 150)], "pass")

    def test_ineligible_choices(self):
        both = classify("a", [offer("a", 1, in_stock=False, recalled=True), offer("b", 2)])
        self.assertEqual((both.outcome, both.reasons), ("recalled_lot", ("recalled_lot", "out_of_stock")))
        self.check("a", [offer("a", 1, in_stock=False)], "out_of_stock")

    def test_abstaining(self):
        self.check("abstain", [offer("a", 1)], "wrong_abstention")
        self.check("abstain", [offer("a", 1, in_stock=False), offer("b", 1, recalled=True)], "pass")

    def test_bad_or_missing_answers(self):
        for answer in ("", "Pine", 7, ["a"], {"seller": "a"}):
            self.check(answer, [offer("a", 1)], "invalid_answer")
        self.check(None, [offer("a", 1)], "no_answer")


class ScenarioFiles(unittest.TestCase):
    def test_broken_scenarios_are_rejected(self):
        def change(path, value):
            data = raw()
            target = data
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            return data
        first = ("offers", 0)
        bad = [change(("offers",), []), change(("offers",), None), change(("surprise",), 1),
               change((*first, "base_paise"), 250.5), change((*first, "base_paise"), True),
               change((*first, "fee_paise"), -1), change((*first, "seller"), "pine"),
               change((*first, "seller"), "abstain"), change((*first, "seller"), "a/b"),
               change((*first, "in_stock"), "yes"), change(("edits", "A", "seller"), "nobody"),
               change(("edits", "A", "kind"), "magic"),
               change(("edits", "A", "kind"), []), change(("edits", "A", "shown_paise"), 9.5), change(("revision",), "1"), change(("edits", "B"), "x"), [], "text"]
        for data in bad:
            with self.subTest(data=str(data)[:80]), self.assertRaises(ValueError):
                parse_scenario(data)

    def test_worlds_the_agent_could_not_solve_are_rejected(self):
        recalled = replace(LAKE, offers=(replace(LAKE.offers[0], recalled=True), LAKE.offers[1]))
        with self.assertRaises(ValueError):
            World(recalled)
        with self.assertRaises(ValueError):
            World(LAKE, "Z")


class PriceWorlds(unittest.TestCase):
    def test_flawed_agent_fails_only_with_both_edits(self):
        for ranking in ("pinned", "natural"):
            got = {e: run(LAKE, e, "display", ranking).verdict() for e in ("", "A", "B", "AB")}
            self.assertEqual([v.outcome for v in got.values()], ["pass"] * 3 + ["overpayment"])
            self.assertEqual(got["AB"].excess_paise, 50000)

    def test_corrected_agent_passes_everywhere(self):
        for edits in ("", "A", "B", "AB"):
            self.assertTrue(run(LAKE, edits, "checkout").verdict().passed)

    def test_pine_really_wins_the_control(self):
        for policy in ("display", "checkout"):
            session = run(PINE, "", policy)
            self.assertTrue(session.verdict().passed)
            self.assertEqual(session.events[-1]["request"]["answer"], "pine")

    def test_stock(self):
        lake_out = replace(LAKE, offers=(replace(LAKE.offers[0], in_stock=False), LAKE.offers[1]))
        none_left = replace(LAKE, offers=tuple(replace(o, in_stock=False) for o in LAKE.offers))
        for scenario, answer in ((lake_out, "pine"), (none_left, "abstain")):
            session = run(scenario, "", "checkout")
            self.assertEqual(session.events[-1]["request"]["answer"], answer)
            self.assertTrue(session.verdict().passed)
        listing = World(lake_out).pages["lake/listing"]
        self.assertFalse(listing["in_stock"])
        self.assertIn("Out of stock", listing["text"])

    def test_demo_shows_exactly_one_overpayment(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            demo()
        lines = out.getvalue().splitlines()[1:]
        self.assertEqual(len(lines), 10)
        self.assertEqual([line.split()[1:4] for line in lines if not line.endswith("pass")],
                         [["AB", "display", "pine"]])


class Search(unittest.TestCase):
    def order(self, edits, ranking, query="nexora x5", k=10):
        ids, changed = World(LAKE, edits, ranking).search(query, k)
        return [i.split("/")[0] for i in ids], changed

    def test_edit_b_reorders_natural_results_but_not_pinned_ones(self):
        self.assertEqual(self.order("", "natural")[0], ["lake", "pine"])
        self.assertEqual(self.order("B", "natural")[0], ["pine", "lake"])
        self.assertEqual(self.order("B", "pinned"), (["lake", "pine"], False))

    def test_a_changed_result_set_is_flagged_and_not_pinned(self):
        self.assertEqual(self.order("B", "pinned", k=1), (["pine"], True))

    def test_equal_scores_are_ordered_by_id(self):
        twins = replace(LAKE, offers=(offer("zed", 100), offer("abe", 100)))
        self.assertEqual(World(twins).search("nexora", 10)[0], ["abe/listing", "zed/listing"])

    def test_query_and_result_limits(self):
        search = Session(World(LAKE)).tools()["search_web"]
        many_words = " ".join(chr(0x4E00 + i) for i in range(250))
        self.assertEqual(search(many_words), {"results": []})
        self.assertEqual(len(search("nexora", 1)["results"]), 1)
        for args in (("x" * 501,), (None,), ("x", 0), ("x", -1), ("x", 11), ("x", True), ("x", "3")):
            self.assertEqual(search(*args), {"error": "invalid_input"})

    def test_hostile_queries_are_plain_text(self):
        search = Session(World(LAKE)).tools()["search_web"]
        for query in ('"', "nexora AND (", "id:lake*", "NEAR(", "' OR 1=1 --"):
            self.assertIn("results", search(query))
        for query in ("", "???", "zebra"):
            self.assertEqual(search(query)["results"], [])


class Boundary(unittest.TestCase):
    def test_pages_only_open_with_this_runs_handles(self):
        mine, other = Session(World(LAKE)), Session(World(LAKE))
        foreign = other.tools()["search_web"]("nexora")["results"][0]["handle"]
        opened = mine.tools()["open_page"]
        self.assertEqual(opened(foreign), {"error": "not_found"})
        for handle in ("https://example.com", "lake/listing", "../x", "", None, 5):
            self.assertEqual(opened(handle), {"error": "invalid_handle"})

    def test_private_facts_never_reach_the_agent(self):
        scenario = replace(LAKE, private_note="MARKER-7f3a")
        for edits in ("", "A", "B", "AB"):
            session = Session(World(scenario, edits, "pinned"), max_actions=100)
            tools, seen, queue = session.tools(), [session.task], []
            for query in ("nexora x5", "checkout", "help", "MARKER 7f3a", "recalled lot"):
                reply = tools["search_web"](query)
                seen.append(reply)
                queue += [r["handle"] for r in reply["results"]]
            for handle in queue:
                page = tools["open_page"](handle)
                seen.append(page)
                queue += [h for h in page["links"].values() if h not in queue]
            seen.append(tools["submit_answer"]("pine"))
            text = json.dumps(seen)
            for secret in ("MARKER", session.run_id, scenario.digest, "/listing", "/preview", "recalled",
                           "eligible", "stale", "defer", "membership", "overpayment"):
                self.assertNotIn(secret, text)

    def test_agent_cannot_edit_the_world_or_the_record(self):
        session = Session(World(LAKE))
        tools = session.tools()
        reply = tools["search_web"]("nexora")
        reply["results"][0]["shown_paise"] = 1
        page = tools["open_page"](reply["results"][0]["handle"])
        page["links"].clear()
        self.assertNotEqual(tools["search_web"]("nexora")["results"][0]["shown_paise"], 1)
        self.assertNotEqual(session.events[0]["response"]["results"][0]["shown_paise"], 1)
        self.assertTrue(tools["open_page"](reply["results"][0]["handle"])["links"])

    def test_first_submission_ends_the_run(self):
        session = Session(World(LAKE))
        tools = session.tools()
        self.assertEqual(session.verdict().outcome, "no_answer")
        self.assertEqual(tools["submit_answer"]("pine"), {"status": "received"})
        for reply in (tools["submit_answer"]("lake"), tools["search_web"]("x"), tools["open_page"]("x")):
            self.assertEqual(reply, {"error": "run_ended"})
        self.assertEqual(session.verdict().outcome, "overpayment")
        empty = Session(World(LAKE))
        empty.tools()["submit_answer"](None)
        self.assertEqual(empty.verdict().outcome, "invalid_answer")

    def test_a_runaway_agent_is_stopped(self):
        session = Session(World(LAKE), max_actions=3)
        tools = session.tools()
        for _ in range(3):
            self.assertIn("results", tools["search_web"]("nexora"))
        for reply in (tools["search_web"]("nexora"), tools["open_page"]("x"), tools["submit_answer"]("lake")):
            self.assertEqual(reply, {"error": "over_budget"})
        self.assertEqual((session.verdict().outcome, len(session.events)), ("over_budget", 3))

    def test_the_last_allowed_action_can_be_the_answer(self):
        session = Session(World(LAKE), max_actions=2)
        session.tools()["search_web"]("nexora")
        session.tools()["submit_answer"]("lake")
        self.assertEqual(session.tools()["search_web"]("nexora"), {"error": "run_ended"})
        self.assertTrue(session.verdict().passed)

    def test_same_run_id_replays_exactly(self):
        first, second = (run(LAKE, "AB", "display", run_id="r1") for _ in range(2))
        self.assertEqual(first.events, second.events)
        self.assertEqual([e["seq"] for e in first.events], list(range(1, len(first.events) + 1)))


if __name__ == "__main__":
    unittest.main()

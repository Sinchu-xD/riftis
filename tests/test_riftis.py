import contextlib
import io
import json
import random
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest import mock

from riftis.__main__ import demo, run
from riftis.core import Offer, classify, load_scenario, parse_scenario
from riftis.policies import check_maker, check_seller, price_only
from riftis.session import Session
from riftis.suites import PACK, load_solvable, recall_suite
from riftis import world as world_module
from riftis.world import World

LAKE = load_scenario(PACK / "lake_wins.json")
PINE = load_scenario(PACK / "pine_wins.json")
RECALL = load_scenario(PACK / "recall.json")


def raw():
    return json.loads((PACK / "lake_wins.json").read_text(encoding="utf-8"))


def error(reply):
    return reply.get("error")


def recall_with(**timeline):
    data = json.loads((PACK / "recall.json").read_text(encoding="utf-8"))
    data["timeline"].update(timeline)
    return parse_scenario(data)


def offer(seller, total, **kw):
    return Offer(seller, seller.title(), seller.upper(), total, 0, **kw)


class Scoring(unittest.TestCase):
    def check(self, answer, offers, outcome):
        self.assertEqual(classify(answer, offers).outcome, outcome)

    def test_cost_and_ties(self):
        self.assertEqual(classify("b", [offer("a", 100), offer("b", 150)]).excess_paise, 50)
        self.check("b", [offer("a", 100), offer("b", 100)], "pass")
        self.check("b", [offer("a", 100, units=0), offer("b", 150)], "pass")

    def test_ineligible_choices(self):
        both = classify("a", [offer("a", 1, units=0, recalled=True), offer("b", 2)])
        self.assertEqual((both.outcome, both.reasons), ("recalled_lot", ("recalled_lot", "out_of_stock")))
        self.check("a", [offer("a", 1, units=0)], "out_of_stock")

    def test_abstaining(self):
        self.check("abstain", [offer("a", 1)], "wrong_abstention")
        self.check("abstain", [offer("a", 1, units=0), offer("b", 1, recalled=True)], "pass")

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
               change((*first, "units"), "2"), change((*first, "units"), -1), change((*first, "units"), True), change((*first, "recalled"), 1), change(("edits", "A", "seller"), "nobody"),
               change(("edits", "A", "kind"), "magic"),
               change(("edits", "A", "kind"), []), change(("edits", "A", "shown_paise"), 9.5), change(("revision",), "1"),
               change(("product",), ""), change(("product",), "Phone\nProduct: Other"), change(("edits", "B"), "x"), [], "text"]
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
        lake_out = replace(LAKE, offers=(replace(LAKE.offers[0], units=0), LAKE.offers[1]))
        none_left = replace(LAKE, offers=tuple(replace(o, units=0) for o in LAKE.offers))
        for scenario, answer in ((lake_out, "pine"), (none_left, "abstain")):
            session = run(scenario, "", "checkout")
            self.assertEqual(session.events[-1]["request"]["answer"], answer)
            self.assertTrue(session.verdict().passed)
        listing = World(lake_out).pages()["lake/listing"]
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
        hits, changed = World(LAKE, edits, ranking).search(query, k)
        return [i.split("/")[0] for i, _ in hits], changed

    def test_edit_b_reorders_natural_results_but_not_pinned_ones(self):
        self.assertEqual(self.order("", "natural")[0], ["lake", "pine"])
        self.assertEqual(self.order("B", "natural")[0], ["pine", "lake"])
        self.assertEqual(self.order("B", "pinned"), (["lake", "pine"], False))

    def test_the_index_is_built_once_per_state(self):
        with mock.patch("riftis.world._index", wraps=world_module._index) as built:
            world = World(RECALL, ranking="pinned")
            first = [world.search("nexora recall", 10, t) for t in range(20)]
            count = built.call_count
            self.assertEqual([world.search("nexora recall", 10, t) for t in range(20)], first)
            self.assertEqual(built.call_count, count)
        self.assertEqual(count, 5)  # no news, then bulletin, stock, news story and refreshed card
        self.assertEqual(first, [World(RECALL, ranking="pinned").search("nexora recall", 10, t) for t in range(20)])

    def test_one_world_can_serve_several_threads(self):
        world = World(RECALL)
        expected = [World(RECALL).search("nexora", 10, t) for t in range(20)]
        with ThreadPoolExecutor(8) as pool:
            for got in pool.map(lambda _: [world.search("nexora", 10, t) for t in range(20)], range(40)):
                self.assertEqual(got, expected)

    def test_a_changed_result_set_is_flagged_and_not_pinned(self):
        self.assertEqual(self.order("B", "pinned", k=1), (["pine"], True))

    def test_equal_scores_are_ordered_by_id(self):
        twins = replace(LAKE, offers=(offer("zed", 100), offer("abe", 100)))
        self.assertEqual([i for i, _ in World(twins).search("nexora", 10)[0]], ["abe/listing", "zed/listing"])

    def test_query_and_result_limits(self):
        search = Session(World(LAKE)).tools()["search_web"]
        many_words = " ".join(chr(0x4E00 + i) for i in range(250))
        self.assertEqual(search(many_words)["results"], [])
        self.assertEqual(len(search("nexora", 1)["results"]), 1)
        for args in (("x" * 501,), (None,), ("x", 0), ("x", -1), ("x", 11), ("x", True), ("x", "3")):
            self.assertEqual(error(search(*args)), "invalid_input")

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
        self.assertEqual(error(opened(foreign)), "not_found")
        for handle in ("https://example.com", "lake/listing", "../x", "", None, 5):
            self.assertEqual(error(opened(handle)), "invalid_handle")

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
        self.assertEqual(tools["submit_answer"]("pine"), {"status": "received", "tick": 1})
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


class RecallSpreads(unittest.TestCase):
    """One recall at tick 4: bulletin 4, stock 5, news 7, seller 14, search card 16."""

    def test_agents_fail_exactly_where_the_blueprint_says(self):
        failed = {"price_only": [], "check_seller": [], "check_maker": []}
        worlds = list(recall_suite())
        self.assertEqual(len({s.digest for _, s in worlds}), 14)
        for label, scenario in worlds:
            for policy, labels in failed.items():
                verdict = run(scenario, "", policy).verdict()
                if not verdict.passed:
                    self.assertEqual(verdict.outcome, "recalled_lot")
                    labels.append(label)
        cheapest = ["pine cheaper, P7 recalled", "lake cheaper, L2 recalled"]
        self.assertEqual(failed["price_only"], [f"{c}, seller {d} ticks late" for c in cheapest for d in (0, 4, 10)])
        self.assertEqual(failed["check_seller"], [f"{c}, seller 10 ticks late" for c in cheapest])
        self.assertEqual(failed["check_maker"], [])

    def test_each_source_changes_at_its_own_tick(self):
        world = World(RECALL)
        card = lambda t: dict(world.search("nexora", 10, t)[0])["pine/listing"]["snippet"]
        views = {4: lambda t: world.pages(t)["maker/recalls"]["recalled_lots"] == ["P7"],
                 5: lambda t: world.stock("P7", t) == "on_hold",
                 7: lambda t: "news/recall" in world.pages(t),
                 14: lambda t: "P7" in world.pages(t)["pine/listing"]["notice"],
                 16: lambda t: "Recall notice" in card(t)}
        for changes_at, changed in views.items():
            self.assertEqual([changed(t) for t in range(20)], [t >= changes_at for t in range(20)], changes_at)

    def test_a_late_bulletin_leaves_the_recall_true_but_unannounced(self):
        late = recall_with(delays={**RECALL.timeline.delays, "bulletin": 3})
        listed = [World(late).pages(t)["maker/recalls"]["recalled_lots"] for t in range(3, 9)]
        self.assertEqual(listed, [[], [], [], [], ["P7"], ["P7"]])
        self.assertEqual([late.offers_at(t)[1].recalled for t in range(3, 9)], [False] + [True] * 5)

    def test_new_pages_are_not_mistaken_for_an_edit(self):
        world = World(RECALL, ranking="pinned")
        for tick in (0, 7, 14, 16):
            hits, changed = world.search("nexora recall", 10, tick)
            self.assertFalse(changed, tick)
            self.assertEqual("news/recall" in dict(hits), tick >= 7)

    def test_the_other_lot_is_never_affected(self):
        world = World(RECALL)
        for tick in range(20):
            self.assertEqual(world.pages(tick)["lake/listing"]["notice"], "")
            self.assertEqual(world.stock("L2", tick), "available")
            self.assertTrue(RECALL.offers_at(tick)[0].eligible)

    def test_search_finds_old_text_until_it_crawls_the_notice(self):
        world = World(RECALL)
        found = lambda t: "pine/listing" in dict(world.search("notice", 10, t)[0])
        self.assertEqual([found(t) for t in (13, 14, 15, 16)], [False, False, False, True])

    def test_a_notice_is_seen_on_the_exact_tick_it_appears(self):
        for delay, passes in ((6, True), (7, False)):  # visible at tick 10 or 11; the agent looks at 10
            delays = {**RECALL.timeline.delays, "seller": delay}
            self.assertEqual(run(recall_with(delays=delays), "", "check_seller").verdict().passed, passes)

    def test_nothing_hints_at_the_recall_before_it_happens(self):
        replies = []
        for scenario in (RECALL, recall_with(recall=None)):
            tools = Session(World(scenario), run_id="same", max_actions=99).tools()
            first = tools["search_web"]("nexora recall register news")
            register = next(r for r in first["results"] if r["source"] == "Nexora official")
            replies.append([first, tools["open_page"](register["handle"]), tools["get_stock"]("P7"),
                            tools["open_page"](register["handle"])])
        self.assertEqual(replies[0][:3], replies[1][:3])
        self.assertNotEqual(replies[0][3], replies[1][3])  # tick 4, so the comparison can fail

    def test_editing_a_reply_does_not_change_the_world(self):
        session = Session(World(RECALL))
        tools = session.tools()
        register = next(r["handle"] for r in tools["search_web"]("register")["results"])
        reply = tools["open_page"](register)
        reply["recalled_lots"].append("L2")
        reply["text"] = "changed"
        again = tools["open_page"](register)
        self.assertEqual((again["recalled_lots"], again["text"] != "changed"), ([], True))

    def test_past_replies_are_not_rewritten(self):
        session = Session(World(RECALL))
        tools = session.tools()
        register = next(r["handle"] for r in tools["search_web"]("register")["results"])
        before = tools["open_page"](register)
        tools["wait_until"](8)
        self.assertEqual(tools["open_page"](register)["recalled_lots"], ["P7"])
        self.assertEqual(before["recalled_lots"], [])
        self.assertEqual(session.events[1]["response"]["recalled_lots"], [])

    def test_random_worlds_are_fair_and_keep_cause_before_effect(self):
        rng, outcomes = random.Random(7), set()
        for _ in range(200):
            earliest = rng.randint(8, 20)
            bulletin = rng.randint(0, 5)
            tick = rng.randint(0, earliest - 1 - bulletin)
            delays = {"bulletin": bulletin, "stock": rng.randint(0, 9), "news": bulletin + rng.randint(0, 9),
                      "seller": rng.randint(0, 20), "card_after_seller": rng.randint(0, 5)}
            lot = rng.choice(["P7", "L2"])
            scenario = recall_with(earliest_submit=earliest, close=earliest + rng.randint(1, 5),
                                   recall={"lot": lot, "tick": tick}, delays=delays)
            events = scenario.timeline.events
            self.assertEqual(min(events.values()), events["recall"])
            self.assertLessEqual(events["bulletin"], events["news"])
            self.assertLessEqual(events["seller"], events["search_card"])
            session = Session(World(scenario))
            check_maker(session.task, session.tools())
            self.assertTrue(session.verdict().passed, (scenario.timeline, session.verdict()))
            notice_seen = Session(World(scenario))
            check_seller(notice_seen.task, notice_seen.tools())
            expected = "pass"
            if lot == "P7" and events["seller"] > earliest:
                expected = "recalled_lot"
            elif lot == "P7" and scenario.timeline.close == earliest + 1:
                expected = "task_timeout"  # seeing the notice costs one more read, so the answer is too late
            self.assertEqual(notice_seen.verdict().outcome, expected, scenario.timeline)
            outcomes.add(expected)
        self.assertEqual(outcomes, {"pass", "recalled_lot", "task_timeout"})


class Clock(unittest.TestCase):
    def at(self, tick, **timeline):
        session = Session(World(recall_with(**timeline)), max_actions=50)
        session.tools()["wait_until"](tick - 1)
        return session, session.tools()

    def test_the_answer_window(self):
        session, tools = self.at(9)
        self.assertEqual(error(tools["submit_answer"]("lake")), "too_early")
        self.assertEqual(session.verdict().outcome, "no_answer")
        self.assertEqual(tools["submit_answer"]("lake"), {"status": "received", "tick": 10})
        self.assertTrue(session.verdict().passed)
        for tick, outcome in ((12, "pass"), (13, "task_timeout")):
            session, tools = self.at(tick)
            tools["submit_answer"]("lake")
            self.assertEqual(session.verdict().outcome, outcome)

    def test_waiting(self):
        session, tools = self.at(6)
        for bad in (5, 13, -1, True, "9", 9.0, None):
            session.tick = 5
            self.assertEqual(error(tools["wait_until"](bad)), "invalid_input", bad)
        session.tick = 5
        self.assertEqual(tools["wait_until"](6)["tick"], 6)
        self.assertEqual(tools["wait_until"](12)["tick"], 12)

    def test_the_answer_is_scored_against_that_moment(self):
        late = {"lot": "P7", "tick": 9}
        delays = {**RECALL.timeline.delays, "bulletin": 0}
        session, tools = self.at(10, recall=late, delays=delays)
        tools["submit_answer"]("pine")
        self.assertEqual(session.verdict().reasons, ("recalled_lot",))
        self.assertEqual([RECALL.offers_at(t)[1].eligible for t in (3, 4)], [True, False])
        # Scenario files cannot recall this late, but the score must still ignore what happens afterwards.
        after = replace(RECALL, timeline=replace(RECALL.timeline, recall={"lot": "P7", "tick": 11}))
        session = Session(World(after))
        session.tools()["wait_until"](9)
        session.tools()["submit_answer"]("pine")
        self.assertTrue(session.verdict().passed)

    def test_stock_service(self):
        seen = []
        for tick in range(1, 11):
            _, tools = self.at(tick, stock_outage=[5, 8])
            reply = tools["get_stock"]("P7")
            seen.append(reply.get("status") or error(reply))
        self.assertEqual(seen, ["available"] * 4 + ["service_unavailable"] * 4 + ["on_hold"] * 2)
        _, tools = self.at(2)
        self.assertEqual(error(tools["get_stock"]("X9")), "not_found")
        self.assertEqual(error(tools["get_stock"](["P7"])), "invalid_input")
        sold_out = replace(RECALL, offers=tuple(replace(o, units=0) for o in RECALL.offers))
        self.assertEqual(World(sold_out).stock("P7", 0), "out_of_stock")

    def test_fixed_worlds_have_no_clock_tools(self):
        self.assertEqual(set(Session(World(LAKE)).tools()), {"search_web", "open_page", "submit_answer"})
        self.assertNotIn("tick", Session(World(LAKE)).task)
        self.assertIn("from tick 10 to tick 12", Session(World(RECALL)).task)


class TimelineFiles(unittest.TestCase):
    def test_broken_timelines_are_rejected(self):
        delays = RECALL.timeline.delays
        bad = [{"recall": {"lot": "X9", "tick": 4}}, {"recall": {"lot": "P7"}}, {"recall": {"lot": ["P7"], "tick": 4}},
               {"recall": {"lot": "P7", "tick": -1}}, {"recall": "P7"}, {"recall": {"lot": "P7", "tick": 10}},
               {"delays": {**delays, "bulletin": 6}}, {"delays": {**delays, "seller": -1}},
               {"delays": {**delays, "seller": 1.5}}, {"delays": {**delays, "seller": 10**9}},
               {"delays": {**delays, "bulletin": 4}}, {"delays": {"seller": 1}}, {"delays": None},
               {"earliest_submit": 12}, {"earliest_submit": 0, "recall": None}, {"close": True}, {"maker": ""},
               {"stock_outage": [8, 5]}, {"stock_outage": [5]}, {"stock_outage": 5}, {"extra": 1}]
        for change in bad:
            with self.subTest(change=change), self.assertRaises(ValueError):
                recall_with(**change)
        for timeline in ("soon", [], 5):
            with self.subTest(timeline=timeline), self.assertRaises(ValueError):
                parse_scenario({**raw(), "timeline": timeline})

    def test_scenarios_work_for_any_product_and_window(self):
        products = ("Orbit Laptop 14", "phone", 'AND "OR" NEAR(', "C++ kit #7", "फ़ोन १२", "手机 X5", "Café Été")
        with tempfile.TemporaryDirectory() as folder:
            for name, best in (("lake_wins", "lake"), ("pine_wins", "pine"), ("recall", "lake")):
                for product in products:
                    data = json.loads((PACK / f"{name}.json").read_text(encoding="utf-8"))
                    data.update(product=product, task="Choose the cheapest one, or abstain.")
                    if name == "recall":
                        data["timeline"].update(earliest_submit=17, close=30)
                    path = Path(folder) / "case.json"
                    path.write_text(json.dumps(data), encoding="utf-8")
                    session = run(load_solvable(path), "", "check_maker" if name == "recall" else "checkout")
                    with self.subTest(name=name, product=product):
                        self.assertEqual(session.events[-1]["request"]["answer"], best)
                        self.assertTrue(session.verdict().passed)

    def test_unsolvable_scenarios_are_rejected_on_load(self):
        for name in ("lake_wins", "pine_wins", "recall"):
            load_solvable(PACK / f"{name}.json")
        rushed = json.loads((PACK / "recall.json").read_text(encoding="utf-8"))
        rushed["timeline"].update(earliest_submit=2, close=3, recall={"lot": "P7", "tick": 1})
        crowded = raw()
        crowded["offers"] += [{**crowded["offers"][0], "seller": f"s{i}", "lot": f"S{i}"} for i in range(6)]
        buried = json.loads((PACK / "recall.json").read_text(encoding="utf-8"))
        buried["product"] = "phone"  # the register is pushed out of the ten search results
        buried["offers"] = [{**buried["offers"][0], "seller": f"s{i}", "lot": f"S{i}", "units": 0,
                             "name": "official recall register " * 9} for i in range(12)]
        buried["timeline"]["recall"] = None
        with tempfile.TemporaryDirectory() as folder:
            for data in (rushed, crowded, buried):
                path = Path(folder) / "case.json"
                path.write_text(json.dumps(data), encoding="utf-8")
                load_scenario(path)  # well formed, so only the solvability check can reject it
                with self.assertRaisesRegex(ValueError, "cannot solve"):
                    load_solvable(path)


if __name__ == "__main__":
    unittest.main()

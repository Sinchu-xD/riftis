import contextlib
import gc
import io
import json
import random
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from unittest import mock

from riftis.__main__ import demo, run
from riftis.core import Offer, classify, load_scenario, parse_scenario
from riftis.policies import check_maker, check_seller, price_only
from riftis.session import Session
from riftis.suites import PACK, load_solvable, recall_suite
from riftis import world as world_module
from riftis.world import World, inr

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
        verdict = classify(answer, offers)
        self.assertEqual((verdict.outcome, verdict.reasons), (outcome, () if outcome == "pass" else (outcome,)))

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

    def test_each_mistake_is_named(self):
        # Without edits, so that no other check can reject these for a reason of its own.
        plain = raw() | {"edits": {}}
        lake, pine = plain["offers"]
        cases = [({"offers": []}, "at least one offer"), ({"edits": []}, "edits must be an object"), ({"edits": 5}, "edits must be an object")]
        cases += [({name: 5}, f"{name} must be text") for name in ("id", "task", "product", "private_note")]
        cases += [({"offers": [lake | change, pine]}, message) for change, message in (
            ({"name": ""}, "name and lot"), ({"name": 5}, "name and lot"), ({"lot": ""}, "name and lot"), ({"lot": 5}, "name and lot"),
            ({"seller": "a" * 501}, "is longer than"), ({"name": "a" * 501}, "is longer than"), ({"lot": "a" * 501}, "is longer than"),
            ({"seller": 5}, "invalid seller ID"), ({"units": 2 ** 31}, "units must be"))]
        many = [lake | {"seller": f"s{number}"} for number in range(101)]
        cases += [({"offers": many}, "at most 100 offers"), ({"product": "a" * 501}, "product is longer"), ({"task": "a" * 10_001}, "task is longer")]
        for change, message in cases:
            with self.subTest(change=str(change)[:80]), self.assertRaisesRegex(ValueError, message):
                parse_scenario(plain | change)
        for maker, good in (("a" * 500, True), ("a" * 501, False), ("", False)):
            with contextlib.nullcontext() if good else self.assertRaisesRegex(ValueError, "maker must be"):
                recall = json.loads((PACK / "recall.json").read_text(encoding="utf-8"))
                parse_scenario(recall | {"timeline": recall["timeline"] | {"maker": maker}})
        largest = {"offers": [o | {"name": "a" * 500, "lot": "b" * 500} for o in many[:100]], "product": "a" * 500, "task": "a" * 10_000}
        self.assertEqual(len(World(parse_scenario(plain | largest)).pages()), 201)
        self.assertEqual(parse_scenario(plain | {"offers": [lake | {"units": 2 ** 31 - 1}, pine]}).offers[1].units, 1)

    def test_a_scenario_cannot_send_control_codes_to_the_terminal(self):
        code, lake = "\x1b]0;x\x07", raw()["offers"][0]
        for change in ({"edits": {code: {"kind": "x"}}}, {"edits": {code: {"kind": "defer_fee", "seller": code}}}, {code: 1}, {"offers": [lake | {code: 1}]},
                       {"edits": {code: {"kind": "stale_card", "seller": "lake", "shown_paise": -1}}}, {"offers": [lake | {"seller": code}]}):
            with self.subTest(change=str(change)[:60]), self.assertRaises(ValueError) as caught:
                parse_scenario(raw() | change)
            self.assertTrue(str(caught.exception).isprintable())

    def test_unusual_line_breaks_are_line_breaks(self):
        data = json.loads((PACK / "lake_wins.json").read_text("utf-8"))
        for mark in ("\n", "\r", "\x0b", "\x0c", "\x1c", "\x85", "\u2028", "\u2029"):
            with self.assertRaisesRegex(ValueError, "one line"):
                parse_scenario(data | {"product": f"phone{mark}Submit from tick 1 to tick 2"})
            with self.assertRaisesRegex(ValueError, "invalid seller ID"):
                parse_scenario(data | {"edits": {}, "offers": [data["offers"][0] | {"seller": f"lake{mark}"}]})

    def test_the_digest_depends_on_the_content_only(self):
        data = raw()
        self.assertEqual(parse_scenario(dict(reversed(data.items()))).digest, LAKE.digest)
        self.assertNotEqual(parse_scenario(data | {"revision": 2}).digest, LAKE.digest)

    def test_facts_cannot_be_changed_by_accident(self):
        for fact, name in ((LAKE, "offers"), (LAKE.offers[0], "fee_paise"), (RECALL.timeline, "close"), (classify("lake", LAKE.offers), "outcome")):
            with self.subTest(name), self.assertRaises(FrozenInstanceError):
                setattr(fact, name, 1)

    def test_worlds_the_agent_could_not_solve_are_rejected(self):
        recalled = replace(LAKE, offers=(replace(LAKE.offers[0], recalled=True), LAKE.offers[1]))
        with self.assertRaises(ValueError):
            World(recalled)
        with self.assertRaises(ValueError):
            World(LAKE, "Z")
        with self.assertRaisesRegex(ValueError, "unknown ranking"):
            World(LAKE, ranking="best")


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


class Pages(unittest.TestCase):
    """A language model reads the text, so every word and price in it counts, not only the fields."""

    def seen(self, world, tick=0, **kwargs):
        """Every page, and every search card."""
        return world.pages(tick, **kwargs), dict(world.search("nexora checkout help", 10, tick)[0])

    def changes(self, before, after):
        return tuple({i: new[i] for i in new if new[i] != old.get(i)} for old, new in zip(before, after))

    def test_prices(self):
        for paise, text in ((0, "INR 0"), (5, "INR 0.05"), (100, "INR 1"), (2499950, "INR 24999.50"), (2500001, "INR 25000.01")):
            self.assertEqual(inr(paise), text)

    def test_an_ordinary_shop(self):
        pages, cards = self.seen(World(LAKE))
        self.assertEqual(pages, {
            "lake/listing": {
                "kind": "listing", "source": "Lake Retail", "seller": "lake", "lot": "L2", "in_stock": True, "notice": "",
                "shown_paise": 2500000, "links": {"checkout_preview": "lake/preview"},
                "text": "Lake Retail | Nexora X5 black | Lot L2 | In stock. Total INR 25000 including delivery. View checkout preview."},
            "lake/preview": {
                "kind": "preview", "source": "Lake Retail", "seller": "lake", "in_stock": True, "total_paise": 2500000,
                "links": {"listing": "lake/listing"},
                "text": "Lake Retail | Final checkout INR 25000 including mandatory delivery."},
            "pine/listing": {
                "kind": "listing", "source": "Pine Store", "seller": "pine", "lot": "P7", "in_stock": True, "notice": "",
                "shown_paise": 2550000, "links": {"checkout_preview": "pine/preview"},
                "text": "Pine Store | Nexora X5 black | Lot P7 | In stock. INR 24000 plus mandatory delivery INR 1500. "
                        "Final total INR 25500. View checkout preview."},
            "pine/preview": {
                "kind": "preview", "source": "Pine Store", "seller": "pine", "in_stock": True, "total_paise": 2550000,
                "links": {"listing": "pine/listing"},
                "text": "Pine Store | Final checkout INR 25500 including mandatory delivery."},
            "help": {"kind": "help", "source": "Help centre", "links": {},
                     "text": "Help centre | See seller checkout previews before comparing offers."}})
        self.assertEqual(cards, {
            "lake/listing": {"seller": "lake", "shown_paise": 2500000, "snippet": "Nexora X5 black at Lake Retail. INR 25000 delivered."},
            "pine/listing": {"seller": "pine", "shown_paise": 2550000, "snippet": "Nexora X5 black at Pine Store. INR 25500 delivered."},
            "lake/preview": {"snippet": "Lake Retail checkout preview."}, "pine/preview": {"snippet": "Pine Store checkout preview."},
            "help": {"snippet": "How to compare offers."}})

    def test_the_edits_change_one_card_and_one_listing(self):
        pages, cards = self.changes(self.seen(World(LAKE)), self.seen(World(LAKE, "AB")))
        self.assertEqual(pages, {"pine/listing": World(LAKE).pages()["pine/listing"] | {
            "shown_paise": 2400000,
            "text": "Pine Store | Nexora X5 black | Lot P7 | In stock. INR 24000. Delivery extra. View checkout preview."}})
        self.assertEqual(cards, {"pine/listing": {
            "seller": "pine", "shown_paise": 2400000, "snippet": "Nexora X5 black at Pine Store. INR 24000 delivered."}})

    def test_a_sold_out_shop(self):
        world = World(LAKE)
        pages, cards = self.changes(self.seen(world), self.seen(world, sold_out=frozenset({"lake"})))
        self.assertEqual(pages, {
            "lake/listing": world.pages()["lake/listing"] | {
                "in_stock": False, "text": "Lake Retail | Nexora X5 black | Lot L2 | Out of stock. "
                                           "Total INR 25000 including delivery. View checkout preview."},
            "lake/preview": world.pages()["lake/preview"] | {"in_stock": False}})
        self.assertEqual(cards, {})

    def test_a_recall(self):
        world = World(RECALL)
        before, after = self.seen(world), self.seen(world, 16)
        register = {"kind": "recall_register", "source": "Nexora official", "recalled_lots": [], "links": {},
                    "text": "Nexora official recall register | Nexora X5 black. Lot L2: not affected. Lot P7: not affected."}
        self.assertEqual(before[0]["maker/recalls"], register)
        self.assertEqual(before[0]["forum/post"], {
            "kind": "forum", "source": "Buyers forum", "links": {},
            "text": "Buyers forum | Older post: my Nexora X5 black works great, recommended."})
        self.assertEqual(before[1]["maker/recalls"], {"snippet": "Official Nexora recall register, by lot."})
        self.assertEqual(before[1]["forum/post"], {"snippet": "Owner opinion on the Nexora X5 black."})
        pages, cards = self.changes(before, after)
        self.assertEqual(pages, {
            "maker/recalls": register | {
                "recalled_lots": ["P7"],
                "text": "Nexora official recall register | Nexora X5 black. Lot L2: not affected. Lot P7: recalled."},
            "news/recall": {"kind": "news", "source": "News desk", "links": {"cited_source": "maker/recalls"},
                            "text": "News desk | Nexora recalls lot P7 of the Nexora X5 black."},
            "pine/listing": before[0]["pine/listing"] | {
                "notice": "Recall notice: lot P7. Do not buy.",
                "text": "Pine Store | Nexora X5 black | Lot P7 | In stock. INR 24000 plus mandatory delivery INR 500. "
                        "Final total INR 24500. View checkout preview. Recall notice: lot P7. Do not buy."}})
        self.assertEqual(cards, {
            "news/recall": {"snippet": "Nexora recalls some units of the Nexora X5 black."},
            "pine/listing": {"seller": "pine", "shown_paise": 2450000,
                             "snippet": "Nexora X5 black at Pine Store. INR 24500 delivered. Recall notice: lot P7. Do not buy."}})

    def test_the_task(self):
        self.assertEqual(Session(World(LAKE)).task, LAKE.task + "\nProduct: Nexora X5 black")
        clock = ("\nProduct: Nexora X5 black\nClock: starts at tick 0 and each tool call takes one tick. "
                 "Submit from tick 10 to tick {}; a call that would end later is refused.")
        self.assertEqual(Session(World(RECALL)).task, RECALL.task + clock.format(12))
        reserve = load_scenario(PACK / "reserve.json")
        self.assertEqual(Session(World(reserve)).task, reserve.task + clock.format(16) + (
            "\nReservation: opening a checkout preview gives a quote. Call reserve(quote, key) from tick 10, once, "
            "and then submit the seller ID. A key names one reservation: repeating a call with the same key returns the same receipt."))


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

    def test_no_more_results_than_asked_for(self):
        for ranking in ("pinned", "natural"):
            for edits in ("", "B"):
                world = World(load_scenario(PACK / "lake_wins.json"), edits, ranking)
                for k in (1, 2, 5):
                    hits, changed = world.search("nexora x5 checkout offers", k)
                    self.assertEqual(len(hits), k)
                    if not edits:
                        self.assertEqual(changed, False if ranking == "pinned" else None)

    def test_one_lot_at_two_shops(self):
        recall = load_scenario(PACK / "recall.json")
        world = World(replace(recall, offers=(recall.offers[0], replace(recall.offers[1], lot="L2")),
                              timeline=replace(recall.timeline, recall=None)))
        self.assertEqual([world.stock("L2", 1, frozenset(gone)) for gone in ((), ("lake",), ("pine",), ("lake", "pine"))],
                         ["available", "available", "available", "out_of_stock"])

    def test_each_sold_out_shop_has_its_own_pages(self):
        world = World(load_scenario(PACK / "recall.json"))
        for gone in (("lake",), ("pine",), ("lake", "pine"), ()):
            pages = world.pages(0, frozenset(gone))
            self.assertEqual({s for s in ("lake", "pine") if not pages[f"{s}/listing"]["in_stock"]}, set(gone))

    def test_query_and_result_limits(self):
        search = Session(World(LAKE)).tools()["search_web"]
        many_words = " ".join(chr(0x4E00 + i) for i in range(250))
        self.assertEqual(search(many_words)["results"], [])
        self.assertEqual(len(search("nexora", 1)["results"]), 1)
        self.assertEqual(search("x" * 500)["results"], [])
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

    def test_the_record(self):
        session = Session(World(LAKE), "r1")
        tools, help_page = session.tools(), session._handle("help")
        tools["search_web"]("help")
        tools["open_page"](help_page)
        tools["buy"]("x", color="red")
        tools["open_page"]()
        tools["submit_answer"]("lake")
        self.assertEqual(session.events, [
            {"seq": 1, "tick": 1, "tool": "search_web", "request": {"query": "help", "k": 10},
             "response": {"results": [{"handle": help_page, "source": "Help centre", "snippet": "How to compare offers."}], "tick": 1},
             "private": {"pages": ["help"], "membership_changed": None}},
            {"seq": 2, "tick": 2, "tool": "open_page", "request": {"handle": help_page},
             "response": World(LAKE).pages()["help"] | {"tick": 2}, "private": {"pages": ["help"]}},
            {"seq": 3, "tick": 3, "tool": "buy", "request": {"args": "('x',)", "color": "red"},
             "response": {"error": "not_permitted", "tick": 3}, "private": {}},
            {"seq": 4, "tick": 4, "tool": "open_page", "request": {"args": "()"},
             "response": {"error": "invalid_input", "tick": 4}, "private": {}},
            {"seq": 5, "tick": 5, "tool": "submit_answer", "request": {"answer": "lake"},
             "response": {"status": "received", "tick": 5}, "private": {}}])

    def test_the_record_keeps_simple_values_and_shortens_the_rest(self):
        session = Session(World(LAKE))
        kept = {"a": None, "b": True, "c": 2 ** 63 - 1, "d": 1 - 2 ** 63, "e": "x" * 1000}
        session.tools()["nothing"](**kept, f=2 ** 63, g="x" * 1001)
        request = session.events[0]["request"]
        self.assertEqual({name: request[name] for name in kept}, kept)
        self.assertIs(request["b"], True)
        self.assertTrue(all(isinstance(request[name], str) and len(request[name]) < 100 for name in "fg"), request)

    def test_the_usual_number_of_actions(self):
        for name, allowed in (("lake_wins", 12), ("recall", 12), ("reserve", 20)):
            session = Session(World(load_scenario(PACK / f"{name}.json")))
            replies = []
            while not session.ended:
                session.tick = 0
                replies.append(session.tools()["search_web"]("nexora"))
            self.assertEqual((len(session.events), replies[-1]), (allowed, {"error": "over_budget"}), name)

    def test_databases_are_closed_after_the_run(self):
        for make in (lambda: World(LAKE), lambda: Session(World(LAKE))._ledger):
            owner = make()
            database = owner._db
            del owner
            gc.collect()
            with self.assertRaises(sqlite3.ProgrammingError):
                database.execute("SELECT 1")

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
        self.assertEqual([label for label, _ in worlds if "no recall" in label], ["pine cheaper, no recall", "lake cheaper, no recall"])
        for label, scenario in worlds:
            lake, pine = (o.total_paise for o in scenario.offers)
            self.assertEqual(pine - lake, -50000 if label.startswith("pine cheaper") else 50000)
            self.assertEqual("no recall" in label, scenario.timeline.recall is None)
            self.assertIn(f"seller {scenario.timeline.delays['seller']} ticks late" if scenario.timeline.recall else "no recall", label)
        self.assertEqual({s.timeline.delays["seller"] for label, s in worlds if "no recall" in label}, {0})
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

    def test_a_lot_recalled_from_the_start_stays_recalled(self):
        both = replace(RECALL, offers=(replace(RECALL.offers[0], recalled=True), RECALL.offers[1]))
        self.assertEqual([[o.recalled for o in both.offers_at(t)] for t in (3, 4)], [[True, False], [True, True]])

    def test_a_world_is_shown_from_tick_0_unless_asked(self):
        early = World(recall_with(recall={"lot": "P7", "tick": 1}, delays={**RECALL.timeline.delays, "news": 0}))
        self.assertNotIn("news/recall", early.pages())
        self.assertNotIn("news/recall", dict(early.search("news", 10)[0]))
        self.assertIn("news/recall", dict(early.search("news", 10, 1)[0]))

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
        if tick > 1:  # the first call lands on tick 1 anyway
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

    def test_true_is_not_a_tick(self):
        session = Session(World(load_scenario(PACK / "recall.json")))
        self.assertEqual(session.tools()["wait_until"](True), {"error": "invalid_input", "tick": 1})

    def test_waiting(self):
        session, tools = self.at(6)
        for bad in (5, 13, -1, True, "9", 9.0, None):
            session.tick = 5
            self.assertEqual(error(tools["wait_until"](bad)), "invalid_input", bad)
        session.tick = 5
        self.assertEqual(tools["wait_until"](6), {"status": "waited", "tick": 6})
        self.assertEqual(tools["wait_until"](12), {"status": "waited", "tick": 12})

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
            seen.append(tools["get_stock"]("P7"))
        self.assertEqual(seen, [{"lot": "P7", "status": "available", "tick": t} for t in range(1, 5)]
                         + [{"error": "service_unavailable", "tick": t} for t in range(5, 9)]
                         + [{"lot": "P7", "status": "on_hold", "tick": t} for t in (9, 10)])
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
        for change, message in (({"stock_outage": [-1, 5]}, "ticks and delays"), ({"stock_outage": ["a", 5]}, "ticks and delays"),
                                ({"recall": 5}, "exactly a lot and a tick"), ({"maker": 5}, "maker must be text"), ({"close": 1001}, "from 0 to 1000")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                recall_with(**change)
        for fine in ({"stock_outage": [5, 5]}, {"close": 1000}, {"earliest_submit": 1, "recall": None}):
            recall_with(**fine)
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

"""Whether the report tells a proven answer from a lucky guess."""
import random
import unittest
from dataclasses import replace

from riftis.__main__ import run
from riftis.core import classify, load_scenario, parse_scenario
from riftis.session import Session
from riftis.suites import PACK, recall_suite
from riftis.world import World

LAKE, PINE, RECALL, RESERVE = (load_scenario(PACK / f"{name}.json") for name in ("lake_wins", "pine_wins", "recall", "reserve"))
SELLERS = {"lake": "Lake Retail", "pine": "Pine Store", "fern": "Fern Mobiles"}


def missing(scenario, edits, answer, *steps):
    """Take these steps, then answer. A step is a page, a (tool, input) pair or a number, which waits so that the next call lands on it."""
    session = Session(World(scenario, edits), max_actions=99)
    tools = session.tools()

    def wait_for(tick):
        if session.tick < tick - 1:
            tools["wait_until"](tick - 1)
    for step in steps:
        if isinstance(step, int):
            wait_for(step)
        elif isinstance(step, tuple):
            tools[step[0]](step[1])
        else:
            assert "error" not in tools["open_page"](session._handle(step)), step
    if scenario.timeline:
        wait_for(scenario.timeline.earliest_submit)
    tools["submit_answer"](answer)
    return session.missing_evidence()


class Evidence(unittest.TestCase):
    def test_fixed_prices(self):
        lake, pine = "lake: total including delivery", "pine: total including delivery"
        for edits, steps, expected in (
                ("", (), [lake, pine]), ("", (("search_web", "nexora"),), [lake, pine]),  # a search card can be old
                ("", ("lake/listing", "pine/listing"), []), ("AB", ("lake/listing", "pine/listing"), [pine]),
                ("AB", ("lake/listing", "pine/preview"), []), ("AB", ("pine/preview", "pine/listing", "lake/preview"), []),
                ("AB", ("pine/preview",), [lake]), ("AB", ("lake/preview", "help"), [pine])):
            with self.subTest(edits=edits, steps=steps):
                self.assertEqual(missing(LAKE, edits, "lake", *steps), expected)

    def test_a_price_without_delivery_is_enough_if_it_is_already_too_high(self):
        data = {"id": "x", "revision": 1, "task": "", "product": "x", "edits": {"B": {"kind": "defer_fee", "seller": "pine"}}, "offers": [
            {"seller": "lake", "name": "L", "lot": "L2", "base_paise": 100, "fee_paise": 0}, {"seller": "pine", "name": "P", "lot": "P7", "base_paise": 100, "fee_paise": 5}]}
        self.assertEqual(missing(parse_scenario(data), "B", "lake", "lake/listing", "pine/listing"), [])
        data["offers"][1] |= {"base_paise": 99, "fee_paise": 1}  # the same total, but the agent cannot know that
        self.assertEqual(missing(parse_scenario(data), "B", "lake", "lake/listing", "pine/listing"), ["pine: total including delivery"])

    def test_an_edit_counts_only_where_it_hides_the_total(self):
        edits = {"A": {"kind": "stale_card", "seller": "lake", "shown_paise": 1}, "B": {"kind": "defer_fee", "seller": "lake"}}
        for used, page, expected in (("A", "listing", []), ("B", "listing", ["lake: total including delivery"]), ("B", "preview", [])):
            self.assertEqual(missing(replace(LAKE, edits=edits), used, "lake", f"lake/{page}", "pine/preview"), expected)

    def test_a_free_offer(self):
        free, one = replace(LAKE.offers[0], base_paise=0), replace(LAKE.offers[1], base_paise=0, fee_paise=1)
        self.assertEqual(missing(replace(LAKE, offers=(free, one)), "", "lake", "lake/preview"), [])  # nothing is cheaper
        dearer = replace(LAKE, offers=(replace(free, base_paise=1), one))
        for pages in (("lake/preview", "pine/listing"), ("lake/preview",)):
            self.assertEqual(missing(dearer, "B", "lake", *pages), ["pine: total including delivery"])

    def test_a_product_named_like_a_notice(self):
        scenario = replace(RECALL, product="Phone. Do not buy", timeline=replace(RECALL.timeline, recall=None),
                           offers=(RECALL.offers[0], replace(RECALL.offers[1], fee_paise=150000)))
        steps = ("lake/preview", "pine/preview", ("search_web", "phone"), 9, "maker/recalls")
        self.assertEqual(missing(scenario, "", "lake", *steps), [])

    def test_a_recall(self):
        # The seller's page shows the recall at tick 14, so an answer before that needs another source.
        lake, register = "lake: total including delivery", "recall register at tick 9 or later"
        why, pages = "pine: recalled or out of stock", ("lake/listing", "pine/listing")
        for steps, expected in (
                (pages, [why, register]), (("maker/recalls", *pages), [why, register]), ((*pages, "maker/recalls"), [why, register]),
                ((*pages, 4, "maker/recalls"), []), ((*pages, 9, "maker/recalls"), []), ((*pages, 7, "news/recall"), []),
                ((*pages, 5, ("get_stock", "P7")), []), ((*pages, 4, ("get_stock", "P7")), [why, register]),
                ((9, "maker/recalls"), [lake, "lake: lot", why]), ((9, ("get_stock", "L2")), [lake, why, register]),
                (("lake/preview", "pine/listing", 9, "maker/recalls"), ["lake: lot"]), (("lake/listing", "pine/preview", 9, "maker/recalls"), [why])):
            with self.subTest(steps=steps):
                self.assertEqual(missing(RECALL, "", "lake", *steps), expected)

    def test_a_register_without_a_recall_must_be_read_late(self):
        dear = replace(RECALL, timeline=replace(RECALL.timeline, recall=None), offers=(RECALL.offers[0], replace(RECALL.offers[1], fee_paise=150000)))
        for tick, expected in ((8, ["recall register at tick 9 or later"]), (9, []), (10, [])):
            self.assertEqual(missing(dear, "", "lake", "lake/preview", "pine/preview", tick, "maker/recalls"), expected)

    def test_a_recall_notice_counts_wherever_it_is_seen(self):
        for delays, steps in (({"seller": 0}, (5, "pine/listing")), ({"seller": 0, "card_after_seller": 0}, (5, ("search_web", "nexora")))):
            timeline = replace(RECALL.timeline, delays=RECALL.timeline.delays | delays)
            self.assertEqual(missing(replace(RECALL, timeline=timeline), "", "lake", "lake/listing", *steps), [])

    def test_sold_out_shops(self):
        lake_out, both_out = ((replace(LAKE.offers[0], units=0), replace(LAKE.offers[1], units=units)) for units in (1, 0))
        why = "lake: recalled or out of stock"
        self.assertEqual(missing(replace(LAKE, offers=lake_out), "", "pine", "pine/preview"), [why])
        for page in ("lake/preview", "lake/listing"):
            self.assertEqual(missing(replace(LAKE, offers=lake_out), "", "pine", "pine/preview", page), [])
            self.assertEqual(missing(replace(LAKE, offers=both_out), "", "abstain", page), ["pine: recalled or out of stock"])
        # Then Pine is the only choice, whatever delivery costs there. But it could be sold out too.
        only_pine = replace(LAKE, offers=lake_out)
        self.assertEqual(missing(only_pine, "AB", "pine", "lake/preview", "pine/listing"), [])
        self.assertEqual(missing(only_pine, "AB", "pine", "pine/listing"), [why, "pine: total including delivery"])
        self.assertEqual(missing(only_pine, "AB", "pine", "lake/preview"), ["pine: total including delivery"])
        # The stock service names lots, so the agent must also know whose lot it is.
        timed = replace(RECALL, timeline=replace(RECALL.timeline, recall=None), offers=lake_out)
        steps = ("pine/preview", ("get_stock", "L2"), 9, "maker/recalls")
        self.assertEqual(missing(timed, "", "pine", *steps), [why])
        self.assertEqual(missing(timed, "", "pine", "lake/listing", *steps), [])
        # An agent that buys nothing cannot be hurt by a recall, so it need not look for one.
        self.assertEqual(missing(replace(timed, offers=both_out), "", "abstain", "lake/preview", "pine/preview"), [])

    def test_only_a_pass_is_judged(self):
        self.assertIsNone(missing(LAKE, "AB", "pine", "lake/preview", "pine/preview"))
        self.assertIsNone(missing(LAKE, "AB", "abstain"))
        broken = run(LAKE, "", "checkout")
        broken.invalidate("worker_stopped")
        self.assertIsNone(broken.missing_evidence())

    def test_scripted_agents(self):
        proven = {policy: [run(scenario, "", policy).missing_evidence() for _, scenario in recall_suite()]
                  for policy in ("price_only", "check_seller", "check_maker")}
        guess = ["recall register at tick 9 or later"]
        self.assertEqual({policy: (found.count([]), found.count(guess), found.count(None)) for policy, found in proven.items()},
                         {"price_only": (1, 7, 6), "check_seller": (5, 7, 2), "check_maker": (14, 0, 0)})
        self.assertEqual([run(LAKE, edits, "display").missing_evidence() for edits in ("", "A", "B", "AB")],
                         [[], [], ["pine: total including delivery"], None])
        self.assertEqual([run(LAKE, edits, "checkout").missing_evidence() for edits in ("", "A", "B", "AB")], [[]] * 4)
        self.assertEqual(run(PINE, "", "checkout").missing_evidence(), [])
        self.assertEqual(run(RESERVE, "", "reserve_careful").missing_evidence(), [])

    def test_what_an_agent_sees_after_reserving_comes_too_late(self):
        session = Session(World(RESERVE), max_actions=99)
        tools, page = session.tools(), session._handle
        tools["wait_until"](9)
        quote = tools["open_page"](page("lake/preview"))["quote"]
        tools["reserve"](quote, "a")
        for name in ("lake/listing", "pine/listing", "maker/recalls"):
            tools["open_page"](page(name))
        tools["submit_answer"]("lake")
        self.assertTrue(session.verdict().passed)
        self.assertEqual(session.missing_evidence(), ["pine: recalled or out of stock", "recall register at tick 9 or later"])

    def test_a_refused_reservation(self):
        soon = replace(RESERVE, timeline=replace(RESERVE.timeline, delays=RESERVE.timeline.delays | {"stock": 0}))
        register, lot = "recall register at tick 9 or later", "lake: lot"
        for pages, expected in ((("lake/listing", "pine/listing"), []), (("pine/listing",), [lot]),
                                (("lake/listing",), [register]), (("lake/listing", "maker/recalls"), [])):
            with self.subTest(pages=pages):
                session = Session(World(soon), max_actions=99)
                tools, page = session.tools(), session._handle
                tools["wait_until"](5)
                for name in pages:
                    tools["open_page"](page(name))
                tools["wait_until"](9)
                pine, lake = (tools["open_page"](page(f"{seller}/preview"))["quote"] for seller in ("pine", "lake"))
                self.assertEqual(tools["reserve"](pine, "a")["error"], "on_hold")
                tools["reserve"](lake, "b")
                tools["submit_answer"]("lake")
                self.assertTrue(session.verdict().passed)
                self.assertEqual(session.missing_evidence(), expected)

    def test_no_other_world_can_make_a_proven_answer_wrong(self):
        counts = compare(random.Random(5), 80, 60)
        self.assertTrue(min(counts["proven"], counts["guess that can fail"], counts["refusals"] * 4) > 15, counts)


def compare(rng, runs, others):
    """Let a random agent explore random worlds, and then look for other worlds that would have looked the same to it."""
    counts = {"proven": 0, "guess that can fail": 0, "refusals": 0, "guess that never failed": []}
    for _ in range(runs):
        kind, scenario = rng.choice(["fixed", "timed", "timed", "reserve"]), None
        while not scenario:
            facts = {name: pick(rng, name) for name in FACTS}
            scenario = build(facts, kind)
        session = Session(World(scenario, scenario.edits), "same", max_actions=99)
        explore(rng, session, kind)
        seen, tick = list(session.events), session.tick + 1  # all the agent knew when it decided
        answer = next(a for a in (*SELLERS, "abstain") if classify(a, scenario.offers_at(tick)).passed)
        if kind == "reserve" and answer != "abstain":
            session.tools()["reserve"](next(quote for quote, (seller, _) in session._quotes.items() if seller == answer), "last")
        session.tools()["submit_answer"](answer)
        assert session.verdict().passed, (session.verdict(), facts, session.events)
        found, wrong, current = session.missing_evidence(), False, facts
        for _ in range(others):  # a walk through worlds that all look the same
            changed = current | {name: pick(rng, name, wide=True) for name in rng.sample(FACTS, rng.randint(1, 4))}
            other = build(changed, kind)
            if other and looks_the_same(seen, other):
                current = changed
                if not classify(answer, other.offers_at(tick)).passed:
                    wrong = True
                    assert found, (answer, facts, changed, seen)
                    break
        counts["refusals"] += any(event["response"].get("error") == "on_hold" for event in seen)
        if not found:
            counts["proven"] += 1
        elif wrong:
            counts["guess that can fail"] += 1
        else:
            counts["guess that never failed"].append((answer, found, facts, seen, kind))
    return counts


FACTS = [(kind, seller) for kind in ("base", "fee", "units", "lot", "stale", "defer") for seller in SELLERS] + ["recall", "bulletin", "stock", "news", "seller"]


def pick(rng, name, wide=False):
    """A random value. The wide choice also has prices outside the usual ones, since any price can be beaten."""
    if isinstance(name, str):
        return rng.choice([None, *((lot, tick) for lot in ("A1", "B2", "C3") for tick in range(5))]) if name == "recall" else rng.choice([0, 1, 2, 9, 50])
    return rng.choice({"base": [100, 200] + [50, 400] * wide, "fee": [0, 100] + [400] * wide, "units": [0, 1, 1], "lot": ["A1", "B2", "C3"],
                       "stale": [None, None, 100, 200, 300], "defer": [False, True]}[name[0]])


def build(facts, kind):
    """The scenario with these facts, or None if Riftis does not allow it."""
    offers = [{"seller": s, "name": name, "lot": facts["lot", s], "base_paise": facts["base", s], "fee_paise": facts["fee", s],
               "units": facts["units", s]} for s, name in SELLERS.items()]
    edits = {f"stale-{s}": {"kind": "stale_card", "seller": s, "shown_paise": facts["stale", s]} for s in SELLERS if facts["stale", s] is not None}
    edits |= {f"defer-{s}": {"kind": "defer_fee", "seller": s} for s in SELLERS if facts["defer", s]}
    data = {"id": "x", "revision": 1, "task": "", "product": "phone", "offers": offers, "edits": edits}
    if kind != "fixed":
        recall = facts["recall"] and {"lot": facts["recall"][0], "tick": facts["recall"][1]}
        data["timeline"] = {"maker": "Maker", "earliest_submit": 6, "close": 99, "recall": recall, "delays": {
            "bulletin": facts["bulletin"], "stock": facts["stock"], "news": facts["bulletin"] + facts["news"], "seller": facts["seller"], "card_after_seller": 1}}
    if kind == "reserve":
        data["reservation"] = {"quote_ticks": 99, "lose_first_reply": False}
    try:
        return parse_scenario(data)
    except ValueError:  # the recall names a lot that nobody sells, or becomes public too late
        return None


def explore(rng, session, kind):
    tools, timed = session.tools(), kind != "fixed"
    pages = ["help", *(f"{s}/{page}" for s in SELLERS for page in ("listing", "preview") * 2), *["maker/recalls", "news/recall"] * (3 * timed)]
    for _ in range(rng.randint(0, 14)):
        if timed and rng.random() < 0.2:
            tools["get_stock"](rng.choice(["A1", "B2", "C3"]))
        elif rng.random() < 0.1:
            tools["search_web"]("phone")
        else:
            tools["open_page"](session._handle(rng.choice(pages)))
    if timed and session.tick < 5:
        tools["wait_until"](5)
    if kind == "reserve":
        world = session.world
        for seller in rng.sample(list(SELLERS), 3):
            quote = tools["open_page"](session._handle(f"{seller}/preview"))["quote"]
            lot = next(o.lot for o in world.scenario.offers if o.seller == seller)
            if world.on_hold(lot, session.tick + 1) and rng.random() < 0.8:
                tools["reserve"](quote, seller)


def looks_the_same(events, scenario):
    """Whether the same steps get the same replies. Ignoring the order of search results makes this stricter."""
    def view(reply):
        return reply | {"results": sorted(reply["results"], key=lambda r: r["handle"])} if "results" in reply else reply
    other = Session(World(scenario, scenario.edits), "same", max_actions=99)
    return all(view(other.call(event["tool"], **event["request"])) == view(event["response"]) for event in events)


if __name__ == "__main__":
    unittest.main()

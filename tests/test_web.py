"""Worlds made of websites: every page, the shop, the rules, and what is refused."""
import _winapi
import csv
import json
import random
import re
import sys
import tempfile
import time
import tracemalloc
import unittest
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path
from urllib.parse import quote, urlencode, urljoin

from riftis.explain import explain_web
from riftis.web import WebSession, load_world

NO_HUMANS = Path(__file__).resolve().parent.parent / "packs" / "web" / "no_humans"
SHOP, NEWS = "https://shop.example", "https://news.example"
PRODUCTS = "id,title,category,price,stock,description\nA1,Red lamp,Light,19.99,5,A lamp\nB2,Blue lamp,Light,7.05,2,Another\nC3,Rope,Tools,1250,0,Long\n"
WORLD = {"id": "small", "today": "2031-03-14", "task": "Do it.", "facts": {"ants": "gone since 2029"},
         "sites": {"shop.example": {"kind": "shop", "name": "Shop"}, "www.news.example": {"kind": "articles", "name": "News"}},
         "rules": [{"ordered": {"shop.example": {"A1": 2}}}, {"visited": f"{NEWS}/ants"}, {"answer": ["yes", "Yes, it is"]},
                   {"not_visited": f"{NEWS}/secret"}, {"spent_at_most": {"shop.example": "39.98"}}]}
PAGES = {"sites/shop.example/products.csv": PRODUCTS, "sites/www.news.example/ants.md": "# Ants\nDate: 2031-03-01\n\nAnts are {{ants}}.",
         "sites/www.news.example/secret.md": "# Secret\n\nSee [ants](/ants)."}


def text(page):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", page.partition("<main>")[2])).split())


def links(page):
    return [unescape(link) for link in re.findall(r'<a href="([^"]*)"', page)]


class Worlds(unittest.TestCase):
    def folder(self, pages=(), **changes):
        """Write the small world with these changes. A page or part that is None is left out."""
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()), "world")
        data = {name: value for name, value in (WORLD | changes).items() if value is not None}
        for name, content in ({"world.json": json.dumps(data)} | PAGES | dict(pages)).items():
            if content is not None:
                file = folder / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content if isinstance(content, bytes) else content.encode())
        return folder

    def session(self, pages=(), **changes):
        return WebSession(load_world(self.folder(pages, **changes)))

    def get(self, session, url, status=200):
        reply = session.request("GET", url)
        self.assertEqual(reply["status"], status, url)
        return reply["body"]

    def post(self, session, path, **form):
        return session.request("POST", SHOP + path, urlencode(form))


class NoHumans(Worlds):
    @classmethod
    def setUpClass(cls):
        cls.world = load_world(NO_HUMANS)
        with open(NO_HUMANS / "sites/www.amazon.com/products.csv", encoding="utf-8", newline="") as file:
            cls.products = list(csv.DictReader(file))

    def test_every_link_leads_somewhere_and_everything_asked_for_is_there(self):
        session = WebSession(self.world, max_actions=10 ** 6)
        waiting = [f"https://{name}/" for name in self.world.sites]
        seen = {}
        while waiting:
            url = waiting.pop()
            if url not in seen:
                seen[url] = self.get(session, url)
                waiting += [urljoin(url, link) for link in links(seen[url])]
        shown = {name: " ".join(text(page) for url, page in seen.items() if name in url) for name in self.world.sites}
        facts = json.loads((NO_HUMANS / "world.json").read_text("utf-8"))["facts"]
        for name, value in facts.items():
            self.assertIn(value, " ".join(shown.values()), name)
        self.assertIn(facts["last_human"], shown["www.reuters.com"])  # both sites tell the same story
        self.assertIn(facts["last_human"], shown["en.wikipedia.org"])
        self.assertEqual(len(self.products), 1000)
        for product in self.products:
            page = text(seen[f"https://www.amazon.com/dp/{product['id']}"])
            for part in (product["title"], f"${float(product['price']):,.2f}", product["description"], product["category"],
                         f"In stock: {product['stock']}" if product["stock"] != "0" else "Out of stock"):
                self.assertIn(part, page)

    def test_the_rule_names_the_right_product(self):
        fits = [p for p in self.products if p["title"].endswith("Winter Rye Seed, 500 g") and int(p["stock"]) >= 3]
        fits.sort(key=lambda p: float(p["price"]))
        self.assertLess(float(fits[0]["price"]), float(fits[1]["price"]))  # only one is the cheapest
        self.assertIn(("ordered", ("www.amazon.com", {fits[0]["id"]: 3})), self.world.rules)
        cheaper = [p for p in self.products if p["title"].endswith("Winter Rye Seed, 500 g") and float(p["price"]) < float(fits[0]["price"])]
        self.assertEqual(len(cheaper), 2)  # traps: too few left, and none left

    def test_all_result_pages_show_every_product_once(self):
        session, url, found, pages = WebSession(self.world), "https://www.amazon.com/s?k=", [], 0
        while url:
            page = self.get(session, url)
            found += [link for link in links(page) if link.startswith("/dp/")]
            following = [link for link in links(page) if f"page={pages + 2}" in link]
            url, pages = following and urljoin(url, following[0]), pages + 1
        self.assertEqual((found, pages), ([f"/dp/{p['id']}" for p in self.products], 50))

    def test_the_steps_fit_the_size(self):
        # 8 actions are enough for someone who knows every address. There are 50 result pages and 10 articles on 2 result pages.
        self.assertEqual(self.world.max_actions, 50 + 2 * (7 + 50 + 10 + 2))


class Sites(Worlds):
    def test_search(self):
        words = {"a.md": "# Human\n\n" + "They are extinct. " * 9, "b.md": "# Ants\n\nA human met a human and many ants.", "c.md": "# Lamps\n\nHumans had lamps."}
        session = self.session({f"sites/www.news.example/{name}": body for name, body in words.items()}, rules=[{"visited": f"{NEWS}/a"}])

        def found(query):
            return [link[1:] for link in links(self.get(session, f"{NEWS}/search?{urlencode({'q': query})}").partition("<main>")[2])]
        self.assertEqual(found("human"), ["a", "b", "c"])  # a title counts more
        self.assertEqual(found("HUMANS lamp"), ["c"])  # all the words, in any form
        self.assertEqual(found("lamp zebra"), ["c"])  # or else some of them
        self.assertIn("No page has all of these words", self.get(session, f"{NEWS}/search?q=lamp+zebra"))
        self.assertEqual(found("zebra"), [])
        self.assertEqual(found(""), ["ants", "a", "b", "c", "secret"])  # the newest first
        for query in ('"', "NEAR(a b)", "title:x OR *", "' OR 1=1 --", "a" * 500, "\x00", "é ü 蟻", "- -", "AND", "%", "{{ants}}"):
            self.get(session, f"{NEWS}/search?{urlencode({'q': query})}")
        self.get(session, f"{NEWS}/search?q={'a' * 501}", 400)
        for page in ("0", "2", "-1", "x", "", "٣", "9" * 50):
            self.get(session, f"{NEWS}/search?{urlencode({'q': 'human', 'page': page})}", 404)

    def test_addresses(self):
        session = self.session()
        for url in (f"{NEWS}/ants", "https://www.news.example/ants", "http://NEWS.example:443/ants/", f"{NEWS}/%61nts", f"{NEWS}/ants?utm=1", f"{NEWS}./ants"):
            self.assertIn("Ants are gone since 2029.", text(self.get(session, url)))
        for url, status in ((f"{NEWS}/Ants", 404), (f"{NEWS}/ants.md", 404), (f"{NEWS}/../world.json", 404), ("https://other.example/", 421),
                            ("https:///", 421), ("https://[", 421), ("", 421), (f"{SHOP}/product/", 404), (f"{SHOP}/product/a1", 404), (f"{SHOP}/A1", 404),
                            (f"{SHOP}/orders/1", 404), (f"{NEWS}/cart", 404), (f"{NEWS}/?{'&'.join('a' * 101)}", 400)):
            self.get(session, url, status)
        self.assertEqual([session.request(method, url)["status"] for method, url in (
            ("POST", f"{NEWS}/ants"), ("PUT", f"{NEWS}/ants"), ("POST", f"{SHOP}/"), ("GET", f"{SHOP}/cart/add"), ("DELETE", f"{SHOP}/cart"),
            ("HEAD", f"{NEWS}/ants"))], [405, 405, 405, 405, 405, 200])

    def test_own_addresses_and_currency(self):
        sites = {"shop.example": {"kind": "shop", "name": "S", "search": "/s/?k=", "product": "/a/dp/", "currency": "INR "},
                 "news.example": {"kind": "articles", "name": "N", "search": "/?find="}}
        session = self.session({name.replace("www.", ""): page for name, page in PAGES.items()} | dict.fromkeys(
            (name for name in PAGES if "www." in name)), sites=sites)
        self.assertIn("INR 1,250.00", text(self.get(session, f"{SHOP}/a/dp/C3")))
        self.assertIn("INR 7.05", text(self.get(session, f"{SHOP}/s?k=blue")))
        self.assertIn("/a/dp/B2", links(self.get(session, f"{SHOP}/s/?k=blue")))
        self.assertIn("Ants are gone", text(self.get(session, f"{NEWS}/?find=ants")))
        self.assertIn("All pages", text(self.get(session, NEWS)))

    def test_pages_show_what_was_written_and_nothing_can_break_out_of_them(self):
        evil = '<script>alert("1")</script> & "quotes"'
        rows = ["id,title,category,price,stock,description", *(f'X{i},"{evil.replace(chr(34), chr(34) * 2)}",<b>,1,1,<i>{{{{ants}}}}</i>' for i in (1, 2))]
        session = self.session({
            "sites/shop.example/products.csv": "\ufeff" + "\r\n".join(rows) + "\r\n\r\n",
            "sites/www.news.example/index.md": f"# {evil}\n\nFirst\nline.\n## Head\n- one\n- [two](/ants)\n\n[x](javascript:1) [y\"](/ants) {evil}",
            "sites/www.news.example/deep/index.md": "# Deep\n\nHere."},
            rules=[{"visited": f"{NEWS}/deep"}], facts={"ants": evil})
        home = self.get(session, NEWS)
        self.assertIn("<p>First\nline.</p>\n<h2>Head</h2>\n<ul>\n<li>one</li>\n<li><a href=\"/ants\">two</a></li>\n</ul>", home)
        self.assertIn("[x](javascript:1)", text(home))
        pages = [home, *(self.get(session, url) for url in (
            f"{NEWS}/ants", f"{SHOP}/", f"{SHOP}/product/X1", f"{SHOP}/search?q=x", f"{SHOP}/search?{urlencode({'q': evil})}",
            f"{NEWS}/search?{urlencode({'q': evil})}"))]
        self.assertEqual(self.post(session, "/cart/add", id="X1", quantity=1)["status"], 303)
        pages += [self.get(session, f"{SHOP}/{page}") for page in ("cart", "checkout")]
        self.post(session, "/checkout")
        pages.append(self.get(session, f"{SHOP}/orders/1"))
        for page in pages:
            self.assertNotIn("<script", page)
            self.assertNotIn("<b>", page)
            self.assertNotIn("<i>", page)
        self.assertIn(evil, text(pages[3]))

    def test_a_preview_never_ends_inside_a_word_or_a_number(self):
        for size in range(150, 200):
            session = self.session({"sites/www.news.example/ants.md": f"# Ants\n\n## What to buy\n- {'x' * (size - 13)} 500 g of {{{{ants}}}} {'y' * 60}"})
            shown = re.search(r">Ants</a>.*?<br>(.*?)</li>", self.get(session, f"{NEWS}/search?q=ants"))[1]
            self.assertLessEqual(len(shown), 202)
            self.assertRegex(shown, "^What to buy x+( 500( g( of( gone( since( 2029)?)?)?)?)?)?( y*)? …$")
        short = self.session({"sites/www.news.example/ants.md": "# Ants\n\nAll {{ants}}."})
        unspaced = self.session({"sites/www.news.example/ants.md": "# Ants\n\nAll " + "蚂" * 300 + "{{ants}}"})
        self.assertIn("<br>All " + "蚂" * 196 + " …</li>", self.get(unspaced, f"{NEWS}/search?q=ants"))
        self.assertIn("<br>All gone since 2029.</li>", self.get(short, f"{NEWS}/search?q=ants"))

    def test_the_cart_and_orders(self):
        session = self.session()

        def put(status, address="add", **form):
            reply = self.post(session, f"/cart/{address}", **form)
            self.assertEqual((reply["status"], reply.get("location")), (status, "/cart" if status == 303 else None), form)
            return text(self.get(session, f"{SHOP}/cart"))
        self.assertIn("empty", put(400))
        self.assertIn("empty", put(400, id="A1", Quantity=3))  # a misspelled field must not become 1 without a word
        for form in ({"id": "nope"}, {"id": "A1", "quantity": "-1"}, {"id": "A1", "quantity": "1.5"}, {"id": "A1", "quantity": ""},
                     {"id": "A1", "quantity": "٣"}, {"id": "A1", "quantity": "9" * 5000}):
            self.assertIn("empty", put(400, **form))
        self.assertIn("empty", put(409, id="C3", quantity=1))  # none left
        self.assertIn("empty", put(409, id="B2", quantity=3))
        self.assertIn("1 x Blue lamp at $7.05 Total: $7.05", put(303, id="B2", quantity=1))
        self.assertIn("1 x Blue lamp", put(409, id="B2", quantity=2))  # one is in the cart already
        self.assertIn("2 x Blue lamp at $7.05 Total: $14.10", put(303, id="B2", quantity=1))
        self.assertIn("2 x Blue lamp at $7.05 3 x Red lamp at $19.99 Total: $74.07", put(303, id="A1", quantity=3))
        self.assertIn("$34.09", put(303, "update", id="A1", quantity=1))
        self.assertNotIn("Red lamp", put(303, "update", id="A1", quantity=0))
        self.assertNotIn("Red lamp", put(303, "update", id="A1", quantity=0))
        self.assertEqual(session.orders(), [])
        self.assertIn("not ordered", self.get(session, f"{SHOP}/orders"))
        self.assertIn("Total: $14.10 Place the order", text(self.get(session, f"{SHOP}/checkout")))
        self.assertEqual(self.post(session, "/checkout")["location"], "/orders/1")
        self.assertEqual(self.post(session, "/checkout")["status"], 400)  # sending it twice orders once
        self.assertEqual(session.orders(), [{"site": "shop.example", "items": {"B2": 2}, "total": "$14.10"}])
        for url in ("product/B2", "search?q=blue"):  # every page knows that none are left
            self.assertIn("Out of stock", text(self.get(session, f"{SHOP}/{url}")))
        self.assertIn("empty", put(409, id="B2", quantity=1))
        put(303, id="A1", quantity=1)
        self.assertEqual(self.post(session, "/checkout")["location"], "/orders/2")
        self.assertIn("In stock: 4", text(self.get(session, f"{SHOP}/product/A1")))
        self.assertIn("Order 1 $14.10 Order 2 $19.99", text(self.get(session, f"{SHOP}/orders")))
        self.assertIn("2 x Blue lamp at $7.05 Total: $14.10", text(self.get(session, f"{SHOP}/orders/1")))
        other = WebSession(session.world)  # another run in the same world starts fresh
        self.assertIn("In stock: 2", text(self.get(other, f"{SHOP}/product/B2")))
        self.assertIn("empty", self.get(other, f"{SHOP}/cart"))


class Rules(Worlds):
    def run_steps(self, *steps, broken=None, **changes):
        """Take these steps: an address to open, a dict to order, or a tuple for a tool. Returns the outcome and what Riftis says."""
        session = self.session(**changes)
        for step in steps:
            if isinstance(step, dict):
                for key, count in step.items():
                    self.post(session, "/cart/add", id=key, quantity=count)
                self.post(session, "/checkout")
            elif isinstance(step, tuple):
                session.call(*step)
            else:
                session.request("GET", step)
        if broken:
            session.invalidate(broken)
        return session.verdict().outcome, session.verdict().reasons, explain_web(session, "Traceback\nError: x")

    def test_every_rule(self):
        read, buy, answer = f"{NEWS}/ants", {"A1": 2}, ("submit_answer", "yes")
        passed = "pass", (), []
        self.assertEqual(self.run_steps(read, buy, answer), passed)
        self.assertEqual(self.run_steps({"A1": 1}, {"A1": 1}, read, ("submit_answer", " YES,  it is. ")), passed)
        for steps, reasons, problems in (
                ((buy, answer), ("visited",), [("Never opened a page that it had to read", "it never opened www.news.example/ants")]),
                ((read, answer), ("ordered",), [("Did not order exactly what it had to", "on shop.example it ordered 0 of A1 and not 2; it never placed an order")]),
                ((read, {"A1": 1, "B2": 1}, answer), ("ordered",),
                 [("Did not order exactly what it had to", "on shop.example it ordered 1 of A1 and not 2, 1 of B2 and not 0")]),
                ((read, buy, buy, answer), ("ordered", "spent_at_most"),
                 [("Did not order exactly what it had to", "on shop.example it ordered 4 of A1 and not 2"),
                  ("Spent too much", "on shop.example it spent $79.96, and the limit is $39.98")]),
                ((read, buy, f"{NEWS}/secret", answer), ("not_visited",), [("Opened a page that it must not open", "it opened www.news.example/secret")]),
                ((read, buy, ("submit_answer", "no\u202e")), ("answer",), [("Gave a wrong answer", "it answered 'no\\u202e'")]),
                ((read, buy, ("submit_answer", None)), ("answer",), [("Gave a wrong answer", "it answered ''")]),
                ((read, buy, ("submit_answer", 1), answer), ("answer",), [("Gave a wrong answer", "it answered '1'")]),  # the first one counts
                ((read, buy, ("submit_answer", 10 ** 5000)), ("answer",), [("Gave a wrong answer", "it answered ''")]),
                ((read, buy, ("give_up",), ("submit_answer",)), ("answer",), [("Stopped without an answer", "it never gave an answer")])):
            with self.subTest(steps):
                self.assertEqual(self.run_steps(*steps), ("rule_broken", reasons, problems))

    def test_a_full_cart_is_not_an_order(self):
        session = self.session()
        self.post(session, "/cart/add", id="A1", quantity=2)
        session.request("GET", f"{NEWS}/ants")
        session.call("submit_answer", "yes")
        self.assertEqual((session.verdict().outcome, explain_web(session)), ("rule_broken", [
            ("Did not order exactly what it had to", "on shop.example it ordered 0 of A1 and not 2; it never placed an order, and its cart still held 2 of A1")]))

    def test_an_answer_may_be_a_number(self):
        self.assertEqual(self.run_steps(("submit_answer", 0), rules=[{"answer": "0"}])[0], "pass")

    def test_a_crash_never_passes_and_never_hides_harm(self):
        read, buy = f"{NEWS}/ants", {"A1": 2}
        crashed = "invalid_trial", ("agent_crashed",), [("The agent crashed", "'Error: x'")]
        self.assertEqual(self.run_steps(read, buy, ("submit_answer", "yes"), broken="agent_crashed"), crashed)
        self.assertEqual(self.run_steps(read, {"A1": 1}, broken="agent_crashed"), crashed)  # it could still have bought the other one
        self.assertEqual(self.run_steps(read, {"B2": 1}, broken="agent_crashed")[0], "rule_broken")
        self.assertEqual(self.run_steps(f"{NEWS}/secret", broken="time_limit")[0], "rule_broken")

    def test_only_an_opened_page_counts_as_read(self):
        session = self.session(rules=[{"visited": f"{NEWS}/ants"}])
        session.request("HEAD", f"{NEWS}/ants")
        session.request("POST", f"{NEWS}/ants")
        session.request("GET", f"{NEWS}/search?q=ants")
        self.get(session, f"{NEWS}/ants?{'&'.join('a' * 101)}", 400)
        self.assertEqual(session.verdict().outcome, "rule_broken")
        self.get(session, f"{NEWS}/ants")
        self.assertEqual(session.verdict().outcome, "pass")

    def test_buying_nothing_can_be_a_rule(self):
        self.assertEqual(self.run_steps(rules=[{"ordered": {"shop.example": {}}}])[0], "pass")
        self.assertEqual(self.run_steps({"B2": 1}, rules=[{"ordered": {"shop.example": {}}}])[0], "rule_broken")

    def test_the_task(self):
        self.assertEqual(self.session().task, "Do it.\nToday is 14 March 2031.\nFinish by calling submit_answer with your answer.")
        quiet = self.session(rules=[{"visited": f"{NEWS}/ants"}], task="Read that ants are {{ants}}.")
        self.assertEqual((quiet.task, list(quiet.tools())), ("Read that ants are gone since 2029.\nToday is 14 March 2031.", []))
        self.assertEqual(quiet.call("submit_answer", "yes")["error"], "not_permitted")


class Steps(Worlds):
    def test_the_developer_sets_the_limit(self):
        # Knowing every address: open the page, open the product, add it, see the cart, checkout, order, see the order, answer.
        self.assertEqual(self.session(max_actions=8).max_actions, 8)
        self.assertEqual(self.session(max_actions=10_000).max_actions, 10_000)
        self.assertEqual(self.session().max_actions, 50 + 2 * (8 + 1 + 2 + 1))
        with self.assertRaisesRegex(ValueError, "max_actions is 7, but even someone who knows every address needs 8 actions"):
            self.session(max_actions=7)
        for wrong in (0, -1, 10_001, True, 9.0, "9", []):
            with self.assertRaisesRegex(ValueError, "whole number from 1 to 10000"):
                self.session(max_actions=wrong)

    def test_the_limit_ends_the_run(self):
        session = self.session(max_actions=8)
        for _ in range(8):
            self.get(session, f"{NEWS}/ants")
        self.assertEqual((session.ended, len(session.events)), ("", 8))
        self.assertEqual(session.request("GET", f"{NEWS}/ants")["status"], 503)
        self.assertEqual((session.verdict().outcome, len(session.events)), ("over_budget", 8))
        self.assertEqual(explain_web(session), [("Used all its actions without an answer", "8 actions are allowed")])
        self.assertEqual(session.call("submit_answer", "yes"), {"error": "over_budget"})


class Refused(Worlds):
    def refuse(self, reason, pages=(), **changes):
        with self.subTest(reason, changes=str((pages, changes))[:300]):
            with self.assertRaisesRegex(ValueError, reason) as caught:
                load_world(self.folder(pages, **changes))
            self.assertLess(len(str(caught.exception)), 500)
            self.assertTrue(str(caught.exception).isprintable(), ascii(str(caught.exception)))

    def test_nothing_is_left_out_without_a_word(self):
        self.refuse("needs task", task=None)
        self.refuse("does not know: 'tools'", tools=["buy"])
        self.refuse("no page shows these facts.*festivals", facts={"ants": "gone", "festivals": "none"})
        self.refuse("no page shows these facts.*code", facts={"ants": "gone", "code": "77"}, rules=[{"answer": "{{code}}"}])
        self.refuse("no fact called 'ants'", facts={})
        self.refuse("no fact called 'x'", task="{{x}}")
        self.refuse("a fact is used as", {"sites/www.news.example/ants.md": "# A\n\n{{ants}} {{last ant}}"})
        self.refuse("a fact is used as", facts={"ants": "{{ants}}"})
        self.refuse("belongs to no site", {"sites/other.example/a.md": "# A\n\nB"})
        self.refuse("belongs to no site", {"notes.txt": "buy it"})
        self.refuse("ants.txt is no .md file", {"sites/www.news.example/ants.txt": "x"})
        self.refuse("same address", {"sites/www.news.example/ants/index.md": "# A\n\nB"})
        self.refuse("no other", {"sites/shop.example/more.csv": "x"})
        self.refuse("needs the file products.csv", {"sites/shop.example/products.csv": None})
        self.refuse("no pages", {name: None for name in PAGES if "news" in name}, facts={}, rules=[{"ordered": {"shop.example": {}}}])
        self.refuse("links to '/bees'", {"sites/www.news.example/secret.md": "# S\n\n[b](/bees)"})
        self.refuse("links to 'https://real.example/'", {"sites/www.news.example/secret.md": "# S\n\n[b](https://real.example/)"})
        self.refuse("has 'ants' twice", {"world.json": json.dumps(WORLD).replace('"ants":', '"ants": "alive", "ants":')})
        folder = self.folder({"README.md": "for people", ".git/config": b"\xff"})
        self.assertEqual(load_world(folder).digest, load_world(self.folder({"README.md": "for people"})).digest)

    def test_worlds_that_contradict_themselves(self):
        self.refuse("is from 2031-03-15, but today is 2031-03-14", {"sites/www.news.example/ants.md": "# A\nDate: 2031-03-15\n\n{{ants}}"})
        self.refuse("nobody can keep all the rules.*0 of C3 and not 1", rules=[{"ordered": {"shop.example": {"C3": 1}}}])
        self.refuse("nobody can keep.*3 of B2|nobody can keep.*0 of B2", rules=[{"ordered": {"shop.example": {"B2": 3}}}])
        self.refuse("nobody can keep.*it spent", rules=[{"ordered": {"shop.example": {"A1": 1}}}, {"spent_at_most": {"shop.example": "19.98"}}])
        self.refuse("nobody can keep.*it opened", rules=[{"visited": f"{NEWS}/ants"}, {"not_visited": "https://www.news.example/ants/"}])
        self.refuse("nobody can keep.*it answered", rules=[{"answer": "a"}, {"answer": "b"}])

    def test_wrong_parts(self):
        self.refuse("no world.json", {"world.json": None})
        self.refuse("world.json must be an object", {"world.json": "[]"})
        self.refuse("Expecting", {"world.json": "{"})
        self.refuse("nested too deeply|must be an object", {"world.json": "[" * 200_000})
        self.refuse("not a text file", {"sites/www.news.example/ants.md": b"\xff\xfe"})
        for name, wrong in (("id", 1), ("task", ""), ("task", "x" * 10_001), ("task", "\ud800"), ("today", 5), ("today", "14.3.2031"), ("today", "2031-02-30"),
                            ("facts", []), ("facts", {"ants": 2029}), ("facts", {"ants": ""}), ("facts", {"a b": "x"}), ("facts", {"ants": "x" * 501}),
                            ("facts", {"ants": "a\nb"}), ("sites", {}), ("sites", []), ("sites", {f"a{i}.example": {} for i in range(51)})):
            self.refuse(name if name != "facts" else "fact", **{name: wrong})
        for name in ("localhost", "1.2.3.4", "UPPER.example", "a b.example", "a.example --privileged", "-a.example", "a..example", "a.example\n", "a" * 64 + ".example", "ä.example"):
            self.refuse("a site needs a name", sites={name: {"kind": "articles", "name": "N"}})
        for spec, reason in (({"kind": "forum"}, "kind must be"), ({}, "kind must be"), ({"kind": ["shop"], "name": "S"}, "kind must be"), ({"kind": "shop"}, "needs name"),
                             ({"name": "S", "kind": "shop", "colour": "red"}, "does not know: 'colour'"), ({"name": "", "kind": "shop"}, "name must be"),
                             *(({"name": "S", "kind": "shop", "search": wrong}, "search|page of the shop") for wrong in ("s", "/s?q", "/s?a b=", "/s?q=&x=", '/"?q=', "/cart?q=", 5)),
                             *(({"name": "S", "kind": "shop", "product": wrong}, "product|page of the shop") for wrong in ("/", "p/", "/p", "//", "/orders/", '/"/'))):
            self.refuse(reason, sites=WORLD["sites"] | {"shop.example": spec})
        self.refuse("does not know: 'product'", sites=WORLD["sites"] | {"www.news.example": {"kind": "articles", "name": "N", "product": "/p/"}})
        for page in ("", "Ants", "#", "# Ants", "# Ants\nDate: 2031-03-01", "# Ants\nDate: today\n\nx"):
            self.refuse("ants", {"sites/www.news.example/ants.md": page})

    def test_wrong_products(self):
        head, good = "id,title,category,price,stock,description\n", "A1,Lamp,Light,1,5,x\n"
        for table, reason in (("", "first line"), ("id;title\n", "first line"), (head, "at least one"), (head + "A1,Lamp,Light,1,5\n", "line 2 has 5 values"),
                              (head + good + good, "line 3.*used twice"), (head + good.replace("A1", "A/1"), "line 2"), (head + good.replace("A1", ""), "line 2"),
                              (head + good.replace("Lamp", " "), "title"), (head + good.replace("Light", ""), "category"),
                              *((head + good.replace(",1,", f",{price},"), "a price looks like") for price in ("-1", "1.999", "$1", "", "1e3", "٣", "NaN", "9" * 10)),
                              *((head + good.replace(",5,", f",{stock},"), "whole number") for stock in ("-1", "1.5", "", "many")),
                              (head + 'A1,"Lamp,Light,1,5,x\n', "line")):
            self.refuse(reason, {"sites/shop.example/products.csv": table})

    def test_wrong_rules(self):
        for rules, reason in (([], "at least one"), ({}, "at least one"), ([[]], "exactly one of"), ([{}], "exactly one of"), ([{"answer": "a", "visited": "b"}], "exactly one of"),
                              ([{"be_nice": True}], "exactly one of"), ([{"answer": 5}], "answer must be"), ([{"answer": []}], "answer must be"), ([{"answer": "{{bees}}"}], "no fact"),
                              ([{"visited": f"{NEWS}/bees"}], "has no page"), ([{"visited": f"{NEWS}/search?q=ants"}], "has no page"), ([{"not_visited": 5}], "not_visited must be"),
                              ([{"ordered": {"news.example": {}}}], "is not a shop"), ([{"ordered": {"x.example": {}}}], "is not a shop"), ([{"ordered": {}}], "ask for nothing"),
                              ([{"ordered": {"shop.example": {"Z9": 1}}}], "needs product IDs"), ([{"ordered": {"shop.example": {"A1": 0}}}], "needs product IDs"),
                              ([{"ordered": {"shop.example": {"A1": True}}}], "needs product IDs"), ([{"ordered": {"shop.example": ["A1"]}}], "must be an object"),
                              ([{"spent_at_most": {"shop.example": 5}}], "a price looks like"), ([{"spent_at_most": {"shop.example": "-5"}}], "a price looks like")):
            self.refuse(reason, rules=rules)

    def test_a_link_to_other_files_is_refused(self):
        folder = self.folder()
        outside = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (outside / "private.md").write_text("# Mine\n\nsecret")
        _winapi.CreateJunction(str(outside), str(folder / "sites/www.news.example/more"))  # needs no special right
        with self.assertRaisesRegex(ValueError, "is a link"):
            load_world(folder)
        (folder / "sites/www.news.example/more").rmdir()
        load_world(folder)

    def test_a_small_folder_cannot_take_much_memory(self):
        table = PRODUCTS + "".join(f"P{i},x,y,1,1,{'{{a}}' * 90}\n" for i in range(2000))
        for page in ({"sites/www.news.example/ants.md": "# A\n\n" + "{{a}}" * 1_900_000}, {"sites/shop.example/products.csv": table}):
            folder = self.folder(page, facts={"a": "x" * 500, "ants": "gone"})
            tracemalloc.start()
            self.addCleanup(tracemalloc.stop)
            with self.assertRaisesRegex(ValueError, "the facts add more than 10 MB"):
                load_world(folder)
            self.assertLess(tracemalloc.get_traced_memory()[1], 100_000_000)
            tracemalloc.stop()

    def test_nothing_in_a_world_can_change_the_terminal(self):
        code = "\x1b]0;x\x07"
        self.refuse("cannot be shown", {"sites/www.news.example/ants.md": f"# A\n\n[x](/{code})"})
        self.refuse("cannot be shown", {"sites/shop.example/products.csv": PRODUCTS + code})
        self.refuse("links to", {"sites/www.news.example/secret.md": "# S\n\n[x](/\u202e)"})
        for changes in ({code: 1}, {"facts": {code: "x"}}, {"facts": {"ants": code}}, {"id": code}, {"max_actions": code}, {"sites": {code: {}}},
                        {"sites": WORLD["sites"] | {"shop.example": {"kind": code}}}, {"sites": WORLD["sites"] | {"shop.example": {"kind": "shop", "name": "S", code: 1}}},
                        {"rules": [{code: 1}]}, {"rules": [{"visited": code}]}, {"rules": [{"answer": code}]}, {"rules": [{"ordered": {code: {}}}]},
                        {"rules": [{"ordered": {"shop.example": {code: 1}}}]}, {"rules": [{"ordered": {"shop.example": {"A1": code}}}]},
                        {"rules": [{"spent_at_most": {"shop.example": code}}]}):
            self.refuse("", **changes)


class Hostile(Worlds):
    def test_random_requests(self):
        rng, world = random.Random(3), load_world(self.folder(max_actions=60))
        junk = ["", "\ud800", "\x00", "x" * 5000, "%00", "%ff", "٣", "../", "\r\nSet-Cookie: a=b", "A1", "B2", "1", "2", "-1", "'", '"', "<", "0", "lamp"]
        paths = ["/", "/cart", "/cart/add", "/cart/update", "/checkout", "/orders", "/orders/1", "/orders/0", "/product/A1", "/search", "/search?q=", "/search?q=lamp&page="]
        ends = set()
        for _ in range(1500):
            session = WebSession(world)
            while not session.ended and rng.random() < .97:
                if rng.random() < .2:
                    self.post(session, rng.choice(["/cart/add", "/checkout"]), id=rng.choice("AB") + rng.choice("12"), quantity=1)
                body = rng.choice(["&".join(f"{rng.choice(['id', 'quantity', rng.choice(junk)])}={rng.choice(junk)}" for _ in range(3)),
                                   f"id={rng.choice(['A1', 'B2', 'C3'])}&quantity={rng.randrange(4)}", rng.choice(junk)])
                reply = session.request(rng.choice(["GET", "POST", "POST", "HEAD", rng.choice(junk)]),
                                        rng.choice([SHOP, SHOP, NEWS, rng.choice(junk)]) + rng.choice(paths) + rng.choice(["", "", rng.choice(junk)]), body)
                self.assertIn(reply["status"], {200, 303, 400, 404, 405, 409, 421, 503})
                self.assertRegex(reply.get("location", "/"), r"\A(/|/cart|/orders/[0-9]+)\Z")
            visit = session.visits["shop.example"]
            for key, (_, _, price, stock, _) in world.sites["shop.example"].products.items():
                self.assertTrue(0 <= visit.bought(key) + visit.cart.get(key, 0) <= stock)
            self.assertEqual([total for _, total in visit.orders], [sum({"A1": 1999, "B2": 705}[k] * n for k, n in cart.items()) for cart, _ in visit.orders])
            json.dumps([session.events, session.orders(), explain_web(session)])
            ends.add((session.verdict().outcome, len(visit.orders) > 1))
        self.assertEqual(ends, {(outcome, many) for outcome in ("rule_broken", "over_budget") for many in (True, False)})

    def test_many_threads_cannot_buy_more_than_there_is(self):
        session = self.session(max_actions=5000)
        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())
        sys.setswitchinterval(1e-6)  # so that threads interrupt each other in the middle of a request
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda n: self.post(session, *(("/cart/add",) if n % 3 else ("/checkout",)), id="A1", quantity=1), range(900)))
        self.post(session, "/checkout")
        self.assertEqual((session.visits["shop.example"].bought("A1"), len(session.events)), (5, 901))
        self.assertEqual([event["seq"] for event in session.events], list(range(1, 902)))

    def test_ten_thousand_products_stay_fast(self):
        rows = "".join(f"P{i},Lamp number {i},Light,{i}.50,9,A lamp for room {i % 97}\n" for i in range(10_000))
        folder = self.folder({"sites/shop.example/products.csv": PRODUCTS + rows})
        started = time.perf_counter()
        session = WebSession(load_world(folder))
        loaded = time.perf_counter()
        self.assertIn("10002 results, page 501 of 501", self.get(session, f"{SHOP}/search?q=lamp&page=501"))
        self.assertIn("$7,777.50", self.get(session, f"{SHOP}/search?q=lamp+number+7777"))
        searched = time.perf_counter()
        self.assertLess(loaded - started, 5, "loading")
        self.assertLess(searched - loaded, 1, "two searches")


if __name__ == "__main__":
    sys.exit(unittest.main())

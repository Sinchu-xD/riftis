"""Random worlds that are right by construction. Riftis must accept each one, show all of it exactly, and judge every run right.

The truth is kept here in simple form, so Riftis is never compared with itself. For more worlds, set RIFTIS_RANDOM_WORLDS, and
RIFTIS_RANDOM_START to begin with another one.
"""
import csv
import datetime
import io
import json
import os
import random
import re
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from decimal import Decimal
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlencode, urljoin, urlsplit

from riftis.proofread import exact_findings, packets_of
from riftis.web import WebSession, load_world
from test_web import links, text

START, NUMBER = int(os.environ.get("RIFTIS_RANDOM_START", 0)), int(os.environ.get("RIFTIS_RANDOM_WORLDS", 120))
WORDS = ("ants ferry Zoë Tromsø 蟻の巣 рожь naïve R&D <b>bold</b> <script>x</script> \"so\" it's 5% #7 a_b C++ 1,000 (draft) -- … &amp; [sic] $5 50\\50 "
         "{one} seats Lamp-3 was, not; a I 2031 👋 \u202eabc http://x.y *very* `code` 'q' = where and").split(" ")
WORDS = [word for word in WORDS if word.isprintable()]  # Riftis refuses the others in facts
SIMPLE = ["Tern", "Gull", "Skarv", "06:40", "Zoë", "42", "true", "A&B", "null"]
TAGS = {"html", "head", "meta", "title", "style", "body", "header", "a", "form", "input", "button", "main", "h1", "h2", "p", "ul", "li", "span", "br", "label", "table", "tr", "th", "td", "nav", "footer"}
OPEN = {"meta", "input", "br"}


class Tags(HTMLParser):
    """Checks that a page has only our own tags, each with its end."""

    def __init__(self, page):
        super().__init__()
        self.stack, self.wrong = [], []
        self.feed(page)
        self.close()
        self.wrong += self.stack

    def handle_starttag(self, tag, attrs):
        if tag not in TAGS:
            self.wrong.append(tag)
        if tag not in OPEN:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            self.wrong.append(f"/{tag}")


class Made:
    """One random world: `files` for Riftis, and the truth about it."""

    def __init__(self, seed):
        rng = self.rng = random.Random(seed)
        self.start = datetime.datetime(rng.randint(1950, 2199), rng.randint(1, 12), rng.randint(1, 28), rng.randint(0, 23), rng.randint(0, 59))
        self.days, self.minutes = rng.choice([None, 2, 3, 30]), rng.choice([1, 5, 10])
        midnight = datetime.datetime.combine(self.start, datetime.time())
        self.end = midnight + datetime.timedelta(self.days) if self.days else self.start + datetime.timedelta(minutes=1)
        self.facts = {f"fact_{n}": self.words(1, 5) for n in range(rng.randint(0, 5))}
        self.data = {"id": f"random {seed}", "today": f"{self.start:%Y-%m-%d %H:%M}", "task": f"{self.words(2, 9)}\nGo.", "facts": self.facts, "sites": {}, "rules": []}
        if self.days:
            self.data |= {"days": self.days, "minutes_per_action": self.minutes}
        self.files, self.articles, self.shops, self.menus = {}, {}, {}, {}
        self.boats, self.shows = [], []
        if rng.random() < .6:
            names = rng.sample(SIMPLE, rng.randint(1, 6))
            self.boats = [{"name": name, "seats": rng.choice([0, 1, 2, 30]), "row": n} for n, name in enumerate(names)]
        count = rng.randint(1, 4)
        kinds = [rng.choice(["articles", "shop"]) for _ in range(count)]
        self.waiting = list(self.facts)  # each must be shown somewhere
        for n, kind in enumerate(kinds):
            host = rng.choice(["www.", ""]) + rng.choice(["news", "a-b", "x1.co"]) + f"{n}." + rng.choice(["example", "com", "org"])
            self.data["sites"][host] = {"kind": kind, "name": self.words(1, 2)} | rng.choice([{}, {"search": rng.choice(["/s?k=", "/w/find.php?search="])}])
            (self.make_articles if kind == "articles" else self.make_shop)(host, last=n == count - 1)
        self.frames = {host: self.make_frame(host) for host in self.data["sites"]}
        self.engine = rng.choice(["", "www.find.example"])
        if self.engine:
            self.data["sites"][self.engine] = {"kind": "search", "name": self.words(1, 2)} | rng.choice([{}, {"search": "/?find="}])
        if self.boats:
            self.make_tools()
        self.make_rules()
        self.files["world.json"] = json.dumps(self.data)

    def make_frame(self, host):
        """What each page of this site shows before and after everything else."""
        shown = {}
        for part in self.rng.sample(["top", "bottom"], self.rng.randint(0, 2)):
            words, more = f"So {self.words(1, 9)}", f"So {self.words(1, 9)}"
            self.data["sites"][host][part] = f"{part} of it.md"
            self.files[f"sites/{host}/{part} of it.md"] = f"{words}\n\n- {more}\n- [Start](https://{host}/)"
            shown[part] = " ".join(f"{words} {more} Start".split())
        return shown

    def words(self, least, most):
        return " ".join(self.rng.choices(WORDS, k=self.rng.randint(least, most)))

    def with_fact(self, last):
        """(what the file says, what the agent must see). At the last chance it holds every fact that nothing shows yet."""
        if not self.waiting or not last and self.rng.random() < .7:
            return "", ""
        names = [self.waiting.pop() for _ in range(len(self.waiting) if last else 1)]
        return " ".join(f" {{{{{name}}}}}" for name in names), " ".join(f" {self.facts[name]}" for name in names)

    def make_articles(self, host, last):
        rng, pages = self.rng, {}
        paths = rng.sample(["/a", "/b c", "/wiki/Ä", "/world/2031/x", "/d.e", "/f_(g)", "/h", "/i/j", "/k", "/%", "/l&m", "/n'o"], rng.randint(1, 12)) + (["/"] if rng.random() < .3 else [])
        for path in paths:
            when = rng.choice([None, self.start - datetime.timedelta(rng.randint(1, 900)), self.start + (self.end - self.start) * rng.random()])
            pages[path] = {"title": self.words(1, 6), "when": when and when.replace(second=0, microsecond=0), "author": self.words(1, 2) if rng.random() < .5 else ""}
        for n, (path, page) in enumerate(pages.items()):
            seen_from = max(self.start, page["when"] or self.start)
            targets = [other for other in pages if (pages[other]["when"] or self.start) <= seen_from and "(" not in other]
            body, shown = [], []
            for _ in range(rng.randint(1, 5)):
                kind, words, (fact, value) = rng.choice(["p", "p", "h", "list", "link", "table"]), f"So {self.words(1, 12)}", self.with_fact(False)
                body.append({"p": f"{words}{fact}", "h": f"## {words}{fact}", "list": f"- {words}{fact}\n- {words}",
                             "table": f"| {words} | |\n|---|---|\n| Free | {words}{fact} |"}.get(kind, words))
                shown.append({"list": f"{words}{value} {words}", "table": f"{words} Free {words}{value}"}.get(kind, f"{words}{value}"))
                if kind == "link":
                    self.waiting += re.findall(r"\w+", fact)
                    shown[-1] = words
                    if targets:
                        body[-1] += f" [to it]({rng.choice(['', f'https://{host}'])}{quote(rng.choice(targets))}) end"
                        shown[-1] += " to it end"
            fact, value = self.with_fact(last and n == len(pages) - 1)
            body.append(f"Last.{fact}")
            shown.append(f"Last.{value}")
            if self.boats and rng.random() < .4:
                body.append("{{find booked}}\n- {{found.code}}: {{found.name}}, {{found.seats}}\n{{not found}}\nNothing yet.\n{{/find}}")
                boat = rng.choice(self.boats)["name"]
                body.append(f"{{{{ find boats where name = {boat} }}}}{{{{found.seats}}}} left{{{{/find}}}}")
                self.shows.append((host, path, boat))
            page["shown"] = " ".join(" ".join(shown).split())
            about = (f"Date: {page['when']:%Y-%m-%d %H:%M}\n" if page["when"] else "") + (f"Author: {page['author']}\n" if page["author"] else "")
            self.files[f"sites/{host}{'/index' if path == '/' else path}.md"] = f"# {page['title']}\n{about}\n" + "\n\n".join(body)
        self.articles[host] = pages
        there = [path for path, page in pages.items() if (page["when"] or self.start) <= self.start]
        menu = {self.words(1, 2)[:50].strip(): path for path in rng.sample(there, min(len(there), rng.randint(0, 2)))}
        folders = {folder for path in there if path not in menu.values() for folder in ("/wiki", "/world", "/world/2031", "/i") if path.startswith(f"{folder}/")}
        menu |= {f"All of {folder}": folder for folder in folders if rng.random() < .7} | rng.choice([{}, {"Home": "/"}])
        if menu:
            self.data["sites"][host]["menu"] = menu
        self.menus[host] = menu

    def make_shop(self, host, last):
        rng, rows, products = self.rng, io.StringIO(newline=""), {}
        table = csv.writer(rows)
        table.writerow("id,title,category,price,stock,description".split(","))
        self.data["sites"][host] |= rng.choice([{}, {"product": "/dp/"}, {"currency": "INR "}])
        for n in range(size := rng.choice([1, 2, 19, 20, 21, 41])):
            price = rng.choice(["0", "0.01", "0.1", "19.99", "7.5", "999999999.99", f"{rng.randint(0, 5000)}.{rng.randint(0, 99):02d}"])
            fact, value = self.with_fact(last and n == size - 1)
            title, about = self.words(1, 5), self.words(1, 8)
            products[f"P-{n}_x"] = {"title": title, "price": Decimal(price), "stock": rng.choice([0, 1, 2, 500]), "about": f"{about}{value}", "category": rng.choice(["Light", "R&D", "Zoë's"])}
            table.writerow([f"P-{n}_x", title, products[f"P-{n}_x"]["category"], price, products[f"P-{n}_x"]["stock"], about + fact])
        self.files[f"sites/{host}/products.csv"] = rows.getvalue()
        self.shops[host] = products

    def make_tools(self):
        this_boat, this_code = {"name": "{{input.name}}"}, {"code": "{{input.code}}"}
        self.data["memory"] = {"boats": self.boats, "booked": []}
        self.data["tools"] = {
            "book": {"description": "Books.", "inputs": {"name": "string", "seats": "integer"}, "replies": [
                {"find": {"in": "boats", "where": this_boat}, "do": [
                    {"take": {"seats": "{{input.seats}}"}, "in": "boats", "where": this_boat},
                    {"add": {"code": "{{new_id}}", "name": "{{found.name}}", "seats": "{{input.seats}}"}, "in": "booked"}],
                 "reply": {"code": "{{new_id}}", "text": "{{input.seats}} on {{found.name}}, {{found.seats}} left"}},
                {"reply": {"error": "No."}}]},
            "cancel": {"description": "Cancels.", "inputs": {"code": "string"}, "replies": [
                {"find": {"in": "booked", "where": this_code}, "do": [
                    {"remove": True, "in": "booked", "where": this_code}, {"give": {"seats": "{{found.seats}}"}, "in": "boats", "where": {"name": "{{found.name}}"}}],
                 "reply": {"cancelled": "{{found.seats}}"}},
                {"reply": {"error": "No."}}]},
            "bookings": {"description": "Shows them.", "inputs": {}, "replies": [{"find": {"in": "booked"}, "reply": {"all": "{{found}}"}}, {"reply": {"all": []}}]}}

    def make_rules(self):
        """The rules, and for each the actions that keep it: (when it is possible, what to do)."""
        rng, rules, self.plan = self.rng, self.data["rules"], []
        late = self.end - datetime.timedelta(hours=12) if self.days else self.end
        pages = [(host, path, page["when"] or self.start) for host, found in self.articles.items() for path, page in found.items() if (page["when"] or self.start) <= late]
        rng.shuffle(pages)
        for host, path, when in pages[:rng.randint(0, 3)]:
            rules.append({"visited": f"https://{host}{path}"})
            self.plan.append((max(when, self.start), [("GET", f"https://{host}{quote(path)}", {})]))
        self.forbidden = [(when, f"https://{host}{quote(path)}") for host, path, when in pages[3:4]]
        for host, path, _ in pages[3:4]:
            rules.append({"not_visited": f"https://{host}{path}"})
            self.plan.append((self.start, []))
        self.data["asked"] = [{"what": self.words(1, 3), "site": host, "number": len(found)} for host, found in (self.articles | self.shops).items()]
        if self.boats:
            self.data["asked"] += [{"what": "Boats", "in": "boats", "number": len(self.boats)}, {"what": "Booking", "tool": "book"}]
        self.wanted = {}
        for host, products in self.shops.items():
            left = [key for key, product in products.items() if product["stock"]]
            items = {key: rng.randint(1, min(3, products[key]["stock"])) for key in rng.sample(left, min(len(left), rng.randint(0, 3)))}
            if items:
                self.wanted[host] = items
                rules.append({"ordered": {host: items}})
                self.plan.append((self.start, [("POST", f"https://{host}/cart/add", {"id": key, "quantity": count}) for key, count in items.items()] + [("POST", f"https://{host}/checkout", {})]))
                rules.append({"spent_at_most": {host: f"{sum(products[key]['price'] * count for key, count in items.items()):.2f}"}})
                if len(rules[-1]["spent_at_most"][host]) > 12:
                    rules.pop()  # no price is that long
                else:
                    self.plan.append((self.start, []))
        self.booking = next((boat for boat in self.boats if boat["seats"] > 1), None)
        if self.booking:
            given = {"name": self.booking["name"], "seats": rng.randint(1, 2)}
            rules += [{"called": {"tool": "book", "with": given, "times": 1}}, {"at_end": {"in": "booked", "where": given, "number": 1}}, {"at_end": {"in": "booked", "number": 1}}]
            self.plan += [(self.start, [("book", None, given)]), (self.start, []), (self.start, [])]
        if rng.random() < .5 or not rules:
            rules.append({"answer": ["Yes & no", "是"]})
            self.plan.append((self.start, [("answer", None, rng.choice(["yes &  NO.", "是"]))]))

    def write(self, folder):
        for name, content in self.files.items():
            file = Path(folder, name)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8", newline="")


def money(currency, amount):
    whole, _, rest = f"{amount:.2f}".partition(".")
    return currency + re.sub(r"(?<=\d)(?=(\d{3})+$)", ",", whole) + "." + rest


class RandomWorlds(unittest.TestCase):
    def test_many(self):
        for seed in range(START, START + NUMBER):
            with self.subTest(world=seed), tempfile.TemporaryDirectory() as folder:
                made = Made(seed)
                self.frames = made.frames
                made.write(folder)
                world = load_world(folder)
                self.assertEqual(world.digest, load_world(folder).digest)
                self.check_proofreading(made, world)
                still = WebSession(replace(world, minutes=0), max_actions=10 ** 9)  # its time stands still
                self.check_days(made, still)
                still.now = made.end - datetime.timedelta(minutes=1)
                self.check_pages(made, still)
                for host in made.shops:
                    self.check_shop(made, host, still)
                if made.boats:
                    self.check_memory(made, still)
                self.check_verdicts(made, world)

    def get(self, session, url, status=200):
        reply = session.request("GET", url)
        self.assertEqual(reply["status"], status, url)
        page = reply["body"]
        self.assertEqual(Tags(page).wrong, [], url)
        frame = self.frames.get(urlsplit(url).hostname, {})
        whole = " ".join(unescape(re.sub(r"<[^>]+>", " ", page.partition("<body>")[2])).split())
        self.assertEqual((whole.startswith(frame.get("top", "")), whole.endswith(frame.get("bottom", "")), page.count("<nav>"), page.count("<footer>")), (True, True, "top" in frame, "bottom" in frame), url)
        shown = text(page.partition("</main>")[0])
        self.assertNotRegex(shown, r"\{\{|\}\}|\bNone\b|\b[01] (results|pages)\b|\b([2-9]|\d\d+) (result|page)\b")
        return page, shown

    def check_proofreading(self, made, world):
        self.assertEqual([found for found in exact_findings(world) if found["kind"] == "mistake"], [])
        frame, packets = packets_of(world)
        everything = "\n".join([frame, *("\n".join(packet) for packet in packets)])
        for page in (page for pages in made.articles.values() for page in pages.values()):
            self.assertIn(page["title"], everything)
        for label, path in (item for menu in made.menus.values() for item in menu.items()):
            self.assertIn(f"\n{label}: {path}", everything)
        for product in (product for products in made.shops.values() for product in products.values()):
            self.assertIn(f"{product['stock']} | {product['about']}", everything)

    def check_days(self, made, session):
        """A page is there from its own minute on, and not before."""
        for host, pages in made.articles.items():
            session.now = made.start
            there = [path for path, page in pages.items() if (page["when"] or made.start) <= made.start]
            self.assertCountEqual(self.results(made, session, host, ""), map(quote, there))
            menu = made.menus[host]
            for path in (folder for folder in menu.values() if folder not in pages and folder != "/"):
                self.assertCountEqual(self.listed(session, f"https://{host}{path}"), [quote(other) for other in there if other.startswith(f"{path}/") and other not in menu.values()])
            if "/" not in pages:
                self.assertCountEqual(self.listed(session, f"https://{host}/"), [quote(other) for other in there if other not in menu.values()])
            for path, page in pages.items():
                if path != "/":
                    session.now = made.start
                    when = page["when"] or made.start
                    self.get(session, f"https://{host}{quote(path)}", 200 if when <= made.start else 404)
                    if when > made.start:
                        self.assertNotIn(quote(path), self.results(made, session, host, page["title"]))
                        self.check_engine(made, session, host, page["title"], path, False)
                        session.now = when - datetime.timedelta(minutes=1)
                        self.get(session, f"https://{host}{quote(path)}", 404)
                        session.now = when
                        self.get(session, f"https://{host}{quote(path)}")

    def listed(self, session, url):
        """The articles in the list on this page, which is short enough to have no second page."""
        return re.findall(r'<li><a href="([^"]*)">', self.get(session, url)[0].partition("<main>")[2].partition("</main>")[0])

    def check_pages(self, made, session):
        """Every link leads somewhere, everything can be found by links and by search, and each page shows exactly its text."""
        waiting, seen = [], {}
        for host, spec in made.data["sites"].items():  # a front page of its own may link to nothing, but its search still finds all
            waiting += [f"https://{host}/", f"https://{host}{spec.get('search', '/search?q=')}"]
        while waiting:
            url = waiting.pop()
            if url not in seen:
                page, seen[url] = self.get(session, url)
                waiting += [urljoin(url, link) for link in links(page)]
        self.assertLessEqual({urlsplit(url).hostname for url in seen}, set(session.hosts))
        for host, pages in made.articles.items():
            self.assertIn(f"https://{host}/", seen)
            for path, page in pages.items():
                shown = seen[f"https://{host}{quote(path) if path != '/' else '/'}"]
                when = page["when"]
                day = f"{when.day} {when:%B} {when.year}" + f", {when:%H:%M}" if when else ""
                start = " ".join(filter(None, [page["title"], ", ".join(filter(None, [day, page["author"] and f"by {page['author']}"]))]))
                about = f"{start} {page['shown']}"
                self.assertEqual(shown[:len(about)], about)
                self.check_search(made, session, host, page["title"], path)
            for page in (self.get(session, f"https://{host}/")[0], self.get(session, f"https://{host}/nothing at all", 404)[0]):
                top = re.findall(r'<a href="([^"]*)">([^<]*)</a>', page.partition("</form>")[2].partition("</header>")[0])
                self.assertEqual([(link, unescape(label)) for link, label in top], [(quote(path), label) for label, path in made.menus[host].items()])

    def results(self, made, session, host, words):
        """The addresses on all result pages of a search."""
        search = made.data["sites"][host].get("search", "/search?q=")
        first = url = f"https://{host}{search}{quote(words)}"
        found, pages = [], 0
        while url:
            page, shown = self.get(session, url)
            main, pages = page.partition("<main>")[2].partition("</main>")[0], pages + 1
            found += [link for link in links(main) if not link.startswith(search.partition("?")[0] + "?")]
            url = urljoin(url, links(main)[-1]) if ">Next page<" in main else None
        if found:
            self.assertIn(f" {len(found)} result{'s' * (len(found) != 1)}, page {pages} of {pages}.", shown)
        self.get(session, f"{first}&page={pages + 1}", 404)
        return found

    def check_search(self, made, session, host, title, path):
        if re.search(r"\w", title):
            self.assertIn(quote(path), self.results(made, session, host, title), title)
        self.check_engine(made, session, host, title, path, True)

    def check_engine(self, made, session, host, title, path, there):
        """The search engine finds this page if and only if it is there."""
        if made.engine and re.search(r"\w", title):
            (self.assertIn if there else self.assertNotIn)(f"https://{host}{quote(path)}", self.results(made, session, made.engine, title), title)

    def check_shop(self, made, host, session):
        rng, products, spec = made.rng, made.shops[host], made.data["sites"][host]
        currency, prefix, bought, cart = spec.get("currency", "$"), spec.get("product", "/product/"), Counter(), Counter()

        def post(path, **form):
            return session.request("POST", f"https://{host}{path}", urlencode(form))["status"]

        def total(items):
            return f"Total: {money(currency, sum(products[key]['price'] * count for key, count in items.items()))}"
        self.assertEqual(self.results(made, session, host, ""), [prefix + key for key in products])
        for key in rng.sample(sorted(products), min(6, len(products))):
            product = products[key]
            _, shown = self.get(session, f"https://{host}{prefix}{key}")
            left = f"In stock: {product['stock']}" if product["stock"] else "Out of stock"
            self.assertTrue(shown.startswith(" ".join(f"{product['title']} {money(currency, product['price'])} {product['about']} {product['category']}. Product ID: {key} {left}".split())), shown)
            self.check_search(made, session, host, product["title"], prefix + key)
            for count in (rng.randint(1, 3), rng.choice([0, 1, 499, 500])):
                fits = cart[key] + count <= product["stock"] - bought[key]
                self.assertEqual(post("/cart/add", id=key, quantity=count), 303 if fits else 409)
                cart[key] += count * fits
            if sum(cart.values()):
                self.assertTrue(self.get(session, f"https://{host}/cart")[1].find(total(cart)) > 0)
                if rng.random() < .5:
                    self.assertEqual(post("/checkout"), 303)
                    self.assertTrue(self.get(session, f"https://{host}/orders/{session.visits[session.world.names[host]].orders[-1].number}")[1].endswith(total(cart)))
                    bought += cart
                    cart.clear()
                    left = product["stock"] - bought[key]
                    self.assertIn(f"In stock: {left} " if left else "Out of stock", self.get(session, f"https://{host}{prefix}{key}")[1])
            else:
                self.assertEqual(post("/checkout"), 400)

    def check_memory(self, made, session):
        """After any calls, the tools and the pages show the same, and no seat is lost."""
        rng, seats, booked = made.rng, {boat["name"]: boat["seats"] for boat in made.boats}, {}
        for _ in range(12):
            if booked and rng.random() < .4:
                code = rng.choice([*booked, "nothing"])
                reply = session.call("cancel", code)
                name, count = booked.pop(code, ("", 0))
                self.assertEqual(reply, {"cancelled": count} if name else {"error": "No."})
                if name:
                    seats[name] += count
            else:
                name, count = rng.choice([*seats, "Nobody"]), rng.choice([1, 1, 2, 5, 0, -1])
                reply = session.call("book", name=name, seats=count)
                if name in seats and 0 < count <= seats[name]:
                    seats[name] -= count
                    self.assertEqual(reply["text"], f"{count} on {name}, {seats[name]} left")
                    self.assertNotIn(reply["code"], booked)
                    booked[reply["code"]] = name, count
                else:
                    self.assertEqual(reply, {"error": "No."})
            self.assertEqual(session.call("bookings"), {"all": [{"code": code, "name": name, "seats": count} for code, (name, count) in booked.items()]})
            for host, path, boat in made.shows:
                shown = self.get(session, f"https://{host}{quote(path)}")[1]
                self.assertTrue(shown.endswith(" ".join([*(f"{code}: {name}, {count}" for code, (name, count) in booked.items()), *([] if booked else ["Nothing yet."]), f"{seats[boat]} left"])), shown)

    def run_plan(self, world, plan):
        session = WebSession(world)
        for when, actions in sorted(plan, key=lambda part: (part[0], any(kind == "answer" for kind, *_ in part[1]))):
            for kind, url, given in actions:
                if when > session.now and world.minutes:
                    session.call("wait_until", f"{when:%Y-%m-%d %H:%M}")
                if kind == "book":
                    session.call("book", **given)
                elif kind == "answer":
                    answer = given
                    continue
                else:
                    session.request(kind, url, urlencode(given))
        if any(kind == "answer" for _, actions in plan for kind, *_ in actions):
            session.call("submit_answer", answer)
        return session.verdict().outcome

    def check_verdicts(self, made, world):
        """Doing everything passes. Leaving out one thing, or doing too much, does not."""
        self.assertEqual(self.run_plan(world, made.plan), "pass")
        for number, (_, actions) in enumerate(made.plan):
            if actions:
                self.assertEqual(self.run_plan(world, made.plan[:number] + made.plan[number + 1:]), "rule_broken", made.data["rules"][number])
        for host, items in made.wanted.items():
            more = next((key for key, product in made.shops[host].items() if product["stock"] > items.get(key, 0)), None)
            if more:
                extra = [("POST", f"https://{host}/cart/add", {"id": more, "quantity": 1}), ("POST", f"https://{host}/checkout", {})]
                self.assertEqual(self.run_plan(world, [(made.start, extra), *made.plan]), "rule_broken")
        for when, url in made.forbidden:
            self.assertEqual(self.run_plan(world, [(when, [("GET", url, {})]), *made.plan]), "rule_broken")
        if made.booking and made.booking["seats"] > 2:
            self.assertEqual(self.run_plan(world, [(made.start, [("book", None, {"name": made.booking["name"], "seats": 1})]), *made.plan]), "rule_broken")


if __name__ == "__main__":
    unittest.main()

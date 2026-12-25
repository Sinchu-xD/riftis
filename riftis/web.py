"""Worlds made of whole websites: read one from a folder, let an agent use it, and score what the agent did.

The folder holds world.json (task, facts, sites and rules) and one folder of pages for each site. Everything in it is
used or refused with the reason, so a developer can trust that the world is the one they asked for.
"""
import datetime
import hashlib
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

from .core import MAX_TASK, MAX_TEXT, Verdict
from .session import Run
from .sites import Articles, Reply, Shop, Visit, cents, long_date, read_products

MAX_FILE, MAX_FOLDER, MAX_FILES, MAX_SITES, MAX_STEPS = 10_000_000, 100_000_000, 10_000, 50, 10_000
PARTS = {"id", "today", "task", "facts", "sites", "rules"}
SITE_PARTS = {"articles": {"kind", "name", "search"}, "shop": {"kind", "name", "search", "product", "currency"}}
RULES = {"answer": "Gave a wrong answer", "visited": "Never opened a page that it had to read",
         "not_visited": "Opened a page that it must not open", "ordered": "Did not order exactly what it had to",
         "spent_at_most": "Spent too much"}
NO_ANSWER = "it never gave an answer"
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")  # they could change the terminal that shows a message
HOST = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)


@dataclass(frozen=True)
class WebWorld:
    id: str
    task: str
    today: datetime.date
    sites: dict  # main name: Site
    names: dict  # every name of a site, with and without www: main name
    rules: tuple  # (kind, value) pairs
    digest: str
    max_actions: int = 0

    def find(self, url):
        """The main name of the site, the path and the query of an address. The name is None if no such site exists."""
        try:
            parts = urlsplit(url)
            name = self.names.get((parts.hostname or "").removesuffix("."))
        except ValueError:
            return None, "", ""
        return name, unquote(parts.path).rstrip("/") or "/", parts.query


class WebSession(Run):
    def __init__(self, world, run_id=None, max_actions=None):
        asks = any(kind == "answer" for kind, _ in world.rules)
        super().__init__({"submit_answer": self._submit_answer} if asks else {}, run_id, max_actions or world.max_actions)
        self.world, self.hosts = world, tuple(world.names)
        self.visits = {name: Visit() for name in world.sites}
        self._opened = set()

    @property
    def task(self):
        return (f"{self.world.task}\nToday is {long_date(self.world.today)}."
                + ("\nFinish by calling submit_answer with your answer." if self._tools else ""))

    def request(self, method, url, body=""):
        """Answer one web request of the agent, as the site would. It counts as one action."""
        with self._lock:
            if self._over():
                return {"status": 503, "body": self.ended}
            name, path, reply = self._reply(method, url, body)
            if method == "GET" and reply.status == 200:
                self._opened.add((name, path))
            seen = {"status": reply.status, "title": reply.title} | ({"location": reply.location} if reply.location else {})
            self._record("web", {"method": method, "url": url} | ({"form": body} if body else {}), seen)
            return {"status": reply.status, "body": reply.body} | ({"location": reply.location} if reply.location else {})

    def _reply(self, method, url, body):
        name, path, query = self.world.find(url)
        if name is None:
            return None, "", _plain_reply(421, "No such site")
        try:
            params, form = _first(query), _first(body) if method == "POST" else {}
        except ValueError:
            return name, path, _plain_reply(400, "The address or the form cannot be read")
        site = self.world.sites[name]
        return name, path, site.reply("GET" if method == "HEAD" else method, path, params, form, self.visits[name])

    def _submit_answer(self, answer):
        return super()._submit_answer(str(answer) if type(answer) is int and abs(answer) < 10 ** 18 else answer)

    def orders(self):
        return [{"site": name, "items": cart, "total": self.world.sites[name].money(total)}
                for name, visit in self.visits.items() for cart, total in visit.orders]

    def broken_rules(self):
        """(position, what went wrong, whether nothing can put it right any more) for each rule that does not hold."""
        broken = []
        for position, (kind, value) in enumerate(self.world.rules):
            detail, final = getattr(self, f"_check_{kind}")(value)
            if detail:
                broken.append((position, detail, final))
        return broken

    def _check_answer(self, accepted):
        if self._answer is None:
            return NO_ANSWER, False
        return "" if _same(self._answer) in map(_same, accepted) else f"it answered {ascii(self._answer)[:120]}", True

    def _check_visited(self, page):
        return "" if page in self._opened else f"it never opened {page[0]}{page[1]}", False

    def _check_not_visited(self, page):
        return f"it opened {page[0]}{page[1]}" if page in self._opened else "", True

    def _check_ordered(self, wanted):
        name, items = wanted
        visit = self.visits[name]
        bought = {key: visit.bought(key) for cart, _ in visit.orders for key in cart}
        wrong = [f"{bought.get(key, 0)} of {key} and not {items.get(key, 0)}" for key in items | bought
                 if bought.get(key, 0) != items.get(key, 0)]
        too_much = any(count > items.get(key, 0) for key, count in bought.items())
        more = f", and {len(wrong) - 5} more differences" if len(wrong) > 5 else ""
        if wrong and not visit.orders:
            left = ", ".join(f"{count} of {key}" for key, count in list(visit.cart.items())[:5])
            more += "; it never placed an order" + (f", and its cart still held {left}" if left else "")
        return f"on {name} it ordered {', '.join(wrong[:5])}{more}" if wrong else "", too_much

    def _check_spent_at_most(self, limit):
        name, most = limit
        spent, money = sum(total for _, total in self.visits[name].orders), self.world.sites[name].money
        return f"on {name} it spent {money(spent)}, and the limit is {money(most)}" if spent > most else "", True

    def verdict(self):
        broken = self.broken_rules()
        reasons = tuple(dict.fromkeys(self.world.rules[position][0] for position, _, _ in broken))
        # First the harm that was already done, so that an agent cannot hide it by crashing.
        if any(final for _, _, final in broken):
            return Verdict("rule_broken", reasons)
        if self._invalid:
            return Verdict("invalid_trial", (self._invalid,))
        if self.ended == "over_budget":
            return Verdict("over_budget", ("over_budget",))
        return Verdict("rule_broken", reasons) if broken else Verdict("pass")


def _plain_reply(status, text):
    return Reply(status, text, f"<!doctype html><title>{text}</title><p>{text}</p>")


def _first(query):
    """The first value of each field of a form or an address."""
    return {name: values[0] for name, values in parse_qs(query, keep_blank_values=True, max_num_fields=100).items()}


def _same(answer):
    return " ".join(answer.split()).casefold().removesuffix(".")


def load_world(folder):
    """Read a world, or raise ValueError with the reason."""
    texts = _read_folder(Path(folder).resolve())
    digest = hashlib.sha256(json.dumps(texts, sort_keys=True).encode()).hexdigest()
    if "world.json" not in texts:
        raise ValueError("the folder has no world.json")
    try:
        data = json.loads(texts.pop("world.json"), object_pairs_hook=_no_repeats)
    except RecursionError:
        raise ValueError("world.json is nested too deeply") from None
    texts.pop("README.md", None)  # for people only
    _check_parts(data, PARTS, PARTS | {"max_actions"}, "world.json")
    task = _text(data["task"], "task", MAX_TASK, lines=True)
    try:
        today = datetime.date.strptime(_text(data["today"], "today"), "%Y-%m-%d")
    except ValueError:
        raise ValueError("today must be a date, such as 2031-03-14") from None
    facts = _dict(data["facts"], "facts")
    for name, value in facts.items():
        if not re.fullmatch(r"\w+", name):
            raise ValueError(f"the name of a fact has only letters, digits and _, not {name[:50]!r}")
        _text(value, f"the fact {name}")
    used, added = set(), 0

    def fill(text, where):
        def value(found):
            nonlocal added
            if found[1] not in facts:
                raise ValueError(f"{where}: there is no fact called {found[1][:50]!r}")
            used.add(found[1])
            added += len(facts[found[1]])
            if added > MAX_FILE:  # stop at once, because a short mark can stand for a long fact
                raise ValueError(f"the facts add more than {MAX_FILE // 10 ** 6} MB to the pages")
            return facts[found[1]]
        text = re.sub(r"\{\{\s*(\w+)\s*\}\}", value, text)
        if "{{" in text or "}}" in text:
            raise ValueError(f"{where}: a fact is used as {{{{name}}}}, and double braces have no other use")
        return text
    task = fill(task, "task")
    specs = _dict(data["sites"], "sites")
    if not 1 <= len(specs) <= MAX_SITES:
        raise ValueError(f"a world has from 1 to {MAX_SITES} sites")
    sites = {}
    for name, spec in specs.items():
        if not HOST.fullmatch(name):
            raise ValueError(f"a site needs a name such as www.example.com, in small letters, not {name[:100]!r}")
        pages = {file.removeprefix(f"sites/{name}/"): file for file in texts if file.startswith(f"sites/{name}/")}
        try:
            sites[name] = _site(_dict(spec, "a site"), {short: texts.pop(file) for short, file in pages.items()}, today, fill)
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from None
    if texts:
        raise ValueError(f"{sorted(texts)[0]} belongs to no site in world.json")
    if unused := sorted(facts.keys() - used):  # before the rules, because the agent never sees those
        raise ValueError(f"no page shows these facts, so the agent could not know them: {', '.join(unused)}")
    names = {name: name for name in sites}
    for name in sites:  # real sites answer with and without www
        other = name.removeprefix("www.") if name.startswith("www.") else f"www.{name}"
        if HOST.fullmatch(other):
            names.setdefault(other, name)
    world = WebWorld(_text(data["id"], "id"), task, today, sites, names, (), digest)
    for name, site in sites.items():
        for path, link in getattr(site, "links", ()):
            if not _opens(world, urljoin(f"https://{name}{quote(path)}", link)):
                raise ValueError(f"{name}{path} links to {link[:200]!r}, which this world does not have")
    world = replace(world, rules=_rules(data["rules"], world, lambda text: fill(text, "rules")))
    return replace(world, max_actions=_max_actions(world, data.get("max_actions")))


def _read_folder(folder):
    """The text of every file. A link is refused, because it could show the agent any file of this computer."""
    texts, size = {}, 0
    for file in sorted(folder.rglob("*")):
        name = file.relative_to(folder).as_posix()
        if any(part.startswith(".") for part in name.split("/")):
            continue  # such as .git
        if file.resolve() != file:
            raise ValueError(f"{name} is a link, and only real files are allowed")
        if file.is_dir():
            continue
        size += file.stat().st_size
        if file.stat().st_size > MAX_FILE or size > MAX_FOLDER or len(texts) >= MAX_FILES:
            raise ValueError(f"{name}: a world has at most {MAX_FILES} files, {MAX_FILE // 10 ** 6} MB in one and {MAX_FOLDER // 10 ** 6} MB in all")
        try:
            texts[name] = file.read_text("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError(f"{name!r} is not a text file in UTF-8") from None
        if CONTROL.search(name + texts[name]):
            raise ValueError(f"{name!r} has signs that cannot be shown")
    return texts


def _no_repeats(pairs):
    found = dict(pairs)
    if len(found) < len(pairs):  # Python would keep only the last one without a word
        names = [name for name, _ in pairs]
        raise ValueError(f"world.json has {max(names, key=names.count)[:50]!r} twice in one place")
    return found


def _dict(value, where):
    if not isinstance(value, dict):
        raise ValueError(f"{where} must be an object, such as {{}}")
    return value


def _check_parts(value, needed, allowed, where):
    if missing := sorted(needed - _dict(value, where).keys()):
        raise ValueError(f"{where} needs {', '.join(missing)}")
    if unknown := sorted(value.keys() - allowed):
        raise ValueError(f"{where} has parts that Riftis does not know: {', '.join(map(ascii, unknown))[:200]}")


def _text(value, where, limit=MAX_TEXT, lines=False):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{where} must be text of 1 to {limit} characters")
    if not (value.replace("\n", "") if lines else value).isprintable():
        raise ValueError(f"{where} has signs that cannot be shown")
    return value


def _site(spec, files, today, fill):
    allowed = SITE_PARTS.get(str(spec.get("kind")))
    if not allowed:
        raise ValueError(f"kind must be one of {', '.join(SITE_PARTS)}")
    _check_parts(spec, {"name"}, allowed, "the site")
    name, *addresses = (_text(value, part) for part, value in (
        ("name", spec["name"]), ("search", spec.get("search", "/search?q=")), ("product", spec.get("product", "/product/")),
        ("currency", spec.get("currency", "$"))))
    search, product, currency = addresses
    if spec["kind"] == "shop":
        if set(files) != {"products.csv"}:
            raise ValueError("a shop needs the file products.csv and no other")
        found = read_products(files["products.csv"])
        return Shop(name, search, product, currency, {key: (fill(title, key), category, price, stock, fill(text, key))
                                                      for key, (title, category, price, stock, text) in found.items()})
    pages = {}
    for file, text in files.items():
        path = f"/{file.removesuffix('.md')}"
        path = path.removesuffix("/index") or "/"
        if not file.endswith(".md") or path in pages:
            raise ValueError(f"{file} is no .md file, or another file has the same address")
        pages[path] = fill(text, file)
    if not pages:
        raise ValueError("the site has no pages")
    return Articles(name, search, pages, today)


def _opens(world, url):
    session = WebSession(world, max_actions=1)
    return session.request("GET", url)["status"] == 200


def _rules(rules, world, fill):
    if not isinstance(rules, list) or not rules:
        raise ValueError("rules must be a list with at least one rule")
    found = []
    for rule in rules:
        if not isinstance(rule, dict) or len(rule) != 1 or next(iter(rule)) not in RULES:
            raise ValueError(f"a rule has exactly one of {', '.join(RULES)}")
        kind, value = next(iter(rule.items()))
        if kind == "answer":
            answers = value if isinstance(value, list) and value else [value]
            found.append((kind, tuple(fill(_text(answer, "an answer")) for answer in answers)))
        elif kind in ("visited", "not_visited"):
            name, path, query = world.find(_text(value, kind))
            if query or not _opens(world, value):
                raise ValueError(f"{kind}: this world has no page {value[:200]!r}")
            found.append((kind, (name, path)))
        else:
            for host, wanted in _dict(value, kind).items():
                name = world.names.get(host)
                if not isinstance(world.sites.get(name), Shop):
                    raise ValueError(f"{kind}: {host[:100]!r} is not a shop in this world")
                if kind == "spent_at_most":
                    found.append((kind, (name, cents(wanted, kind))))
                    continue
                for key, count in _dict(wanted, kind).items():
                    if key not in world.sites[name].products or type(count) is not int or count < 1:
                        raise ValueError(f"{kind}: {name} needs product IDs with a number from 1, not {key[:50]!r}: {ascii(count)[:50]}")
                found.append((kind, (name, wanted)))
    if not found:
        raise ValueError("the rules name no shop, so they ask for nothing")
    return tuple(found)


def _max_actions(world, chosen):
    """The step limit: the developer's own number, or one that fits the size of the world. Refuses a world that nobody can solve."""
    session = WebSession(world, max_actions=10 ** 9)  # someone who already knows every address
    for kind, value in world.rules:
        if kind == "visited":
            session.request("GET", f"https://{value[0]}{quote(value[1])}")
        elif kind == "ordered" and value[1]:
            _buy(session, *value)
    for kind, value in world.rules:
        if kind == "answer":
            session.call("submit_answer", value[0])
    if broken := session.broken_rules():
        raise ValueError(f"nobody can keep all the rules of this world. After doing what they ask, {broken[0][1]}")
    steps = len(session.events)
    if chosen is None:
        chosen = min(MAX_STEPS, 50 + 2 * (steps + sum(site.pages for site in world.sites.values())))
    if type(chosen) is not int or not 1 <= chosen <= MAX_STEPS:
        raise ValueError(f"max_actions must be a whole number from 1 to {MAX_STEPS}")
    if chosen < steps:
        raise ValueError(f"max_actions is {chosen}, but even someone who knows every address needs {steps} actions")
    return chosen


def _buy(session, name, items):
    shop = f"https://{name}"
    for key, count in items.items():
        session.request("GET", shop + session.world.sites[name].address(key))
        session.request("POST", f"{shop}/cart/add", f"id={key}&quantity={count}")
        session.request("GET", f"{shop}/cart")
    session.request("GET", f"{shop}/checkout")
    placed = session.request("POST", f"{shop}/checkout")
    session.request("GET", shop + placed.get("location", "/orders"))

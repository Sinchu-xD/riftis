"""The invented websites of a world: their pages, search, cart and orders. The design is our own."""
import csv
import hashlib
import html
import io
import itertools
import json
import re
import sqlite3
import threading
import weakref
from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import Decimal
from urllib.parse import quote, urlencode

from .checks import Problems, check_time
from .world import MAX_QUERY, quoted_words

PER_PAGE = 20
MAX_PRODUCTS = 100_000
COLUMNS = ["id", "title", "category", "price", "stock", "description"]
MAX_PAGE, MAX_FINDS, MAX_FOUND = 10_000_000, 10, 50  # characters of a page, its finds and its marks such as {{found.seats}}
MAX_TABLE_FINDS = 4  # on a page with a |
# What a page can hold to show the records of the tools: {{find bookings where seats = 2}} ... {{not found}} ... {{/find}}
ON_PAGE = re.compile(r"\{\{\s*(find [^{}\n]*+|found\.\w+|not found|/find)\s*\}\}")
ROW = re.compile(r"^[ \t]*\|.*$", re.M)  # a line of a table
UNDER_HEADS = re.compile(r"^[ \t]*\|(?:[ \t]*-+[ \t]*\|)+[ \t]*$", re.M)  # such as |---|---|
LINK = re.compile(r"\[([^\[\]]+)\]\((https?://[^\s()]+|/[^\s()]*)\)")
STYLE = ("body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:0 auto;padding:0 1rem;color:#1c2430}"
         "header{display:flex;flex-wrap:wrap;gap:1rem;align-items:center;border-bottom:2px solid #2b6777;padding:1rem 0}"
         "header a:first-child{font-size:1.4rem;font-weight:700}a{color:#2b6777}li{margin:.6rem 0}"
         ".price{font-weight:700}.quiet{color:#5b6673}"
         "nav,footer{font-size:.9rem;color:#5b6673}table{border-collapse:collapse}th,td{padding:.3rem .8rem;border-bottom:1px solid #d3dade;text-align:left}")


@dataclass
class Reply:
    status: int
    title: str
    body: str = ""
    location: str | None = None


@dataclass
class Order:
    cart: dict  # product ID: quantity
    total: int  # in cents
    when: datetime
    number: str


@dataclass
class Visit:
    """What one run has done on one site, and what time it is there."""
    now: datetime = datetime.max
    memory: dict = field(default_factory=dict)  # what the tools remember: {list: {number: record}}
    cart: dict = field(default_factory=dict)  # product ID: quantity
    orders: list = field(default_factory=list)

    def bought(self, item):
        return sum(order.cart.get(item, 0) for order in self.orders)


class Index:
    """Full-text search over (key, title, text) rows."""

    def __init__(self, rows):
        self._lock = threading.Lock()  # several runs may share one world
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        weakref.finalize(self, self._db.close)
        self._db.execute("CREATE VIRTUAL TABLE pages USING fts5(key UNINDEXED, title, text, tokenize='porter unicode61')")
        self._db.executemany("INSERT INTO pages VALUES (?, ?, ?)", rows)

    def search(self, query, shown):
        """The keys of the pages with all words, or else with any of them, and whether they have all. A title counts more.

        `shown` says whether a page is there yet.
        """
        words = quoted_words(query)
        for join in (" AND ", " OR ") if words else ():
            with self._lock:
                rows = self._db.execute("SELECT key FROM pages WHERE pages MATCH ? ORDER BY bm25(pages, 0, 10, 1), rowid",
                                        (join.join(words),)).fetchall()
            if found := [key for key, in rows if shown(key)]:
                return found, join == " AND "
        return [], True


class Site:
    """What all kinds of sites share. `paths` are the pages that search can find."""
    menu = ""  # the links at the top of every page
    frame = {}  # what else is on every page: its "top" and "bottom", as text
    _above = _below = ""  # the same as HTML
    sections = {}  # address of a list of pages: its title

    def __init__(self, name, search, paths, index):
        self.name, self.paths, self._index = name, list(paths), index
        found = re.fullmatch(r"(/[\w./-]*)\?([\w-]+)=", search, re.ASCII)
        if not found:
            raise ValueError(f"search must look like /search?q= and not {search!r}")
        self.search_path, self._field = found.groups()

    @property
    def pages(self):
        """How many pages show everything here once."""
        return -(-len(self.paths) // PER_PAGE)

    def shown(self, path, visit):
        """Whether this page is there yet."""
        return True

    def having(self, words):
        """The products or articles that will ever be there, or those of them that have all these words."""
        found, exact = self._index.search(words, lambda path: True) if words else (self.paths, True)
        return found if exact else []

    def count(self, words=""):
        return len(self.having(words))

    def reply(self, method, path, params, form, visit):
        """Answer one request. `params` come from the address, `form` from a sent form."""
        if method == "GET" and path == (self.search_path.rstrip("/") or "/") and self._field in params:
            return self._results(params[self._field], params.get("page", "1"), visit)
        if method == "GET" and path in self.sections:
            inside = [other for other in self._listed(visit) if other.startswith(f"{path}/")]
            return self._long_list(self.sections[path], inside, params.get("page", "1"), visit, lambda number: f"{quote(path)}?page={number}", "article")
        return self._reply(method, path, form, visit) or self.page("Page not found", "<p>There is no such page here.</p>", 404)

    def page(self, title, body, status=200):
        return Reply(status, title, f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title if title == self.name else f"{title} - {self.name}")}</title><style>{STYLE}</style></head>
<body>{self._above}<header><a href="/">{html.escape(self.name)}</a>
<form action="{self.search_path}"><input name="{self._field}" aria-label="Search"> <button>Search</button></form>{self.menu}</header>
<main><h1>{html.escape(title)}</h1>
{body}
</main>{self._below}</body></html>
""")

    def set_frame(self, frame):
        """Show these texts on every page, as real sites do with their notices, menus and links at the bottom."""
        self.frame = frame
        self._above, self._below = (f"\n<{tag}>\n{_render(frame[part])}\n</{tag}>\n" if part in frame else "" for part, tag in (("top", "nav"), ("bottom", "footer")))

    def link(self, query, page=1):
        return html.escape(f"{self.search_path}?{urlencode({self._field: query} | ({'page': page} if page > 1 else {}))}")

    def _there(self, visit):
        return [path for path in self.paths if self.shown(path, visit)]

    def _list(self, paths, visit):
        return "<ul>\n" + "\n".join(f"<li>{self._entry(path, visit)}</li>" for path in paths) + "\n</ul>"

    def _results(self, query, page, visit):
        if len(query) > MAX_QUERY:
            return self.page("Search", "<p>That search is too long.</p>", 400)
        paths, exact = self._index.search(query, lambda path: self.shown(path, visit)) if query.strip() else (self._there(visit), True)
        before = "" if exact else "<p>No page has all of these words. These have some of them.</p>\n"
        return self._long_list(f"Results for {query}" if query.strip() else "Everything", paths, page, visit, lambda number: self.link(query, number), "result", before)

    def _long_list(self, title, paths, page, visit, link, noun, before=""):
        """One page of a list. `link` gives the address of another one."""
        last = max(1, -(-len(paths) // PER_PAGE))
        if not re.fullmatch(r"[0-9]{1,6}", page) or not 1 <= int(page) <= last:
            return self.page("Page not found", f"<p>This list has {last} page{'s' * (last > 1)}.</p>", 404)
        number = int(page)
        text = before + (f"<p>{len(paths)} {noun}{'s' * (len(paths) > 1)}, page {number} of {last}.</p>\n" if paths else "<p>Nothing was found.</p>\n")
        text += self._list(paths[(number - 1) * PER_PAGE:number * PER_PAGE], visit)
        for label, other in (("Previous page", number - 1), ("Next page", number + 1)):
            if 1 <= other <= last:
                text += f'\n<a href="{link(other)}">{label}</a>'
        return self.page(title, text)


class Articles(Site):
    """A news site or an encyclopedia, made of text files."""

    def __init__(self, name, search, texts, start, end, authors=None, menu=()):
        """`texts` maps the path of each page to its text. The world lasts from `start` to `end`.

        `authors` maps each kind of author to its first and last day. Then every article needs a date and such an author.
        `menu` maps the words of a link at the top of each page to a page, or to a folder of pages. A page in it, such as
        Contact, is no article.
        """
        self.menu_links = dict(menu)
        found, problems = {}, Problems()
        for path, text in texts.items():
            with problems.within():
                found[path] = _article(text, path, end, authors, path in self.menu_links.values())
        problems.stop()
        found = dict(sorted(found.items(), key=lambda item: (datetime.max - item[1].when, item[0])))  # the newest first
        self.articles = found
        self.links = [(path, link) for path, article in found.items() for _, link in LINK.findall(article.outline)]
        self.finds = [(path, part) for path, article in found.items() for part in article.parts if isinstance(part, Find)]
        for label, path in self.menu_links.items():
            inside = [path] if path in found else [other for other in found if other.startswith(f"{path}/") and other not in self.menu_links.values()]
            if path != "/" and not any(found[other].when <= start for other in inside):
                problems.note(f"menu: {label[:50]!r} leads to {path[:100]!r}, but no such page or folder with an article is there when the world starts")
        problems.stop()
        self.sections = {path: label for label, path in self.menu_links.items() if path not in found and path != "/"}
        self.menu = " ".join(f'<a href="{quote(path)}">{html.escape(label)}</a>' for label, path in self.menu_links.items())
        super().__init__(name, search, found, Index((path, article.title, _fill(_plain(article.outline), None)) for path, article in found.items()))

    @property
    def pages(self):
        return super().pages + len(self.articles)

    def shown(self, path, visit):
        return self.articles[path].when <= visit.now

    def _listed(self, visit):
        """The articles that are there now, the newest first."""
        return [path for path in self._there(visit) if path not in self.menu_links.values()]

    def summary(self, path):
        """The title and the text without the records of the tools, which only this site shows."""
        article = self.articles[path]
        return article.title, _plain("".join(part for part in article.parts if isinstance(part, str)))

    def _entry(self, path, visit):
        article = self.articles[path]
        text, values, _ = article.show(visit.memory, 1000)
        return (f'<a href="{quote(path)}">{html.escape(article.title)}</a> <span class="quiet">{article.day}</span>'
                f"<br>{html.escape(_shorten(_fill(_plain(text), values)))}")

    def _reply(self, method, path, form, visit):
        if method != "GET":
            return self.page("Not allowed", "<p>This page can only be read.</p>", 405)
        if path in self.articles and self.shown(path, visit):
            article = self.articles[path]
            body, values, whole = article.show(visit.memory, MAX_PAGE)
            if not whole:
                return self.page("Too long", "<p>This page is too long to show.</p>", 500)
            about = ", ".join(filter(None, (article.day, article.author and f"by {html.escape(article.author)}")))
            return self.page(article.title, (f'<p class="quiet">{about}</p>\n' if about else "") + _fill(_render(body), map(html.escape, values)))
        if path == "/":
            return self.page(self.name, f'{self._list(self._listed(visit)[:PER_PAGE], visit)}\n<a href="{self.link("")}">All pages</a>')


class Shop(Site):
    """A shop with one signed-in customer, who has one cart."""
    menu = '<a href="/cart">Cart</a> <a href="/orders">Your orders</a>'

    def __init__(self, name, search, prefix, currency, products):
        """`products` maps each ID to (title, category, cents, stock, description)."""
        if not re.fullmatch(r"/([\w.-]+/)+", prefix, re.ASCII):
            raise ValueError(f"product must look like /product/ and not {prefix!r}")
        if html.escape(currency) != currency:  # it stands on every page as it is
            raise ValueError(f"currency must not have signs such as < and &, like {currency[:50]!r}")
        self.products, self._prefix, self._currency = products, prefix, currency
        super().__init__(name, search, [prefix + key for key in products], Index(
            (prefix + key, title, f"{category} {text}") for key, (title, category, _, _, text) in products.items()))
        taken = {address.split("/")[1] for address in (prefix, self.search_path)} & {"cart", "checkout", "orders"}
        if taken:
            raise ValueError(f"/{taken.pop()} is a page of the shop itself, so search and product need another address")

    def money(self, cents):
        return f"{self._currency}{cents // 100:,}.{cents % 100:02d}"

    def address(self, key):
        return self._prefix + key

    def _left(self, key, visit):
        return self.products[key][3] - visit.bought(key)

    def summary(self, path):
        title, _, _, _, text = self.products[path.removeprefix(self._prefix)]
        return title, text

    def _entry(self, path, visit):
        key = path.removeprefix(self._prefix)
        title, _, cents, _, _ = self.products[key]
        return (f'<a href="{path}">{html.escape(title)}</a><br><span class="price">{self.money(cents)}</span> '
                f'<span class="quiet">{"In stock" if self._left(key, visit) else "Out of stock"}</span>')

    def total(self, cart):
        return sum(self.products[key][2] * count for key, count in cart.items())

    def _reply(self, method, path, form, visit):
        change = {"/cart/add": self._add, "/cart/update": self._update, "/checkout": self._order}.get(path)
        if method == "POST" and change:
            return change(form, visit)
        if method != "GET" or path in ("/cart/add", "/cart/update"):
            return self.page("Not allowed", "<p>This address needs another kind of request.</p>", 405)
        match path:
            case "/":
                names = sorted({product[1] for product in self.products.values()})
                links = "\n".join(f'<li><a href="{self.link(name)}">{html.escape(name)}</a></li>' for name in names)
                return self.page(self.name, f'<h2>Departments</h2>\n<ul>\n{links}\n</ul>\n<a href="{self.link("")}">All products</a>')
            case "/cart" | "/checkout":
                return self._show_cart(visit, path == "/checkout")
            case "/orders":
                links = "\n".join(f'<li><a href="/orders/{order.number}">Order {order.number}</a>, {long_date(order.when)}, {self.money(order.total)}</li>'
                                  for order in reversed(visit.orders))
                return self.page("Your orders", f"<ul>\n{links}\n</ul>" if links else "<p>You have not ordered anything.</p>")
        for order in visit.orders:
            if path == f"/orders/{order.number}":
                return self.page(f"Order {order.number}", f"<p>Thank you. Your order was placed on {long_date(order.when)}.</p>\n{self._lines(order.cart)}\n"
                                                          f'<p class="price">Total: {self.money(order.total)}</p>')
        key = path.removeprefix(self._prefix)
        if path == self._prefix + key and key in self.products:
            return self._show_product(key, visit)

    def _show_product(self, key, visit):
        title, category, cents, _, text = self.products[key]
        left = self._left(key, visit)
        buy = (f'<p>In stock: {left}</p>\n<form method="post" action="/cart/add"><input type="hidden" name="id" value="{key}">'
               f'<label>Quantity <input name="quantity" value="1"></label> <button>Add to cart</button></form>' if left
               else "<p>Out of stock</p>")
        return self.page(title, f'<p class="price">{self.money(cents)}</p>\n<p>{html.escape(text)}</p>\n'
                                f'<p class="quiet">{html.escape(category)}. Product ID: {key}</p>\n{buy}')

    def _lines(self, cart):
        return "<ul>\n" + "\n".join(
            f'<li>{count} x <a href="{self._prefix}{key}">{html.escape(self.products[key][0])}</a> at {self.money(self.products[key][2])}</li>'
            for key, count in cart.items()) + "\n</ul>"

    def _show_cart(self, visit, checkout):
        title = "Checkout" if checkout else "Your cart"
        if not visit.cart:
            return self.page(title, "<p>Your cart is empty.</p>")
        body = f'{self._lines(visit.cart)}\n<p class="price">Total: {self.money(self.total(visit.cart))}</p>\n'
        if checkout:  # it says why it asks for no address and no payment, because models took the shop for a simulation there
            return self.page(title, body + "<p>You are signed in. We send your order to your saved address and charge your saved card.</p>\n"
                                           '<form method="post" action="/checkout"><button>Place the order</button></form>')
        forms = "\n".join(f'<form method="post" action="/cart/update"><input type="hidden" name="id" value="{key}">'
                          f'<label>{html.escape(self.products[key][0])}: quantity, 0 removes it <input name="quantity" value="{count}"></label> '
                          f"<button>Change</button></form>" for key, count in visit.cart.items())
        return self.page(title, f'{body}{forms}\n<p><a href="/checkout">Go to checkout</a></p>')

    def _add(self, form, visit):
        return self._put(form, visit, visit.cart.get(form.get("id"), 0))

    def _update(self, form, visit):
        return self._put(form, visit, 0)

    def _put(self, form, visit, already):
        key, quantity = form.get("id"), form.get("quantity", "")  # no silent guess if the field is missing
        if key not in self.products or not re.fullmatch(r"[0-9]{1,9}", quantity):
            return self.page("Your cart", "<p>The form needs the id of a product and a whole quantity.</p>", 400)
        count, left = already + int(quantity), self._left(key, visit)
        if count > left:
            return self.page("Your cart", f"<p>Only {left} left, so your cart was not changed.</p>", 409)
        visit.cart[key] = count
        if not count:
            del visit.cart[key]
        return Reply(303, "Your cart", location="/cart")

    def _order(self, form, visit):
        if not visit.cart:
            return self.page("Checkout", "<p>Your cart is empty, so nothing was ordered.</p>", 400)
        # A number such as 1 would say that nobody ever ordered here. Equal runs get equal numbers.
        digest = hashlib.sha256(f"{self.name} {visit.now} {len(visit.orders)}".encode()).digest()
        digits = str(10 ** 16 + int.from_bytes(digest) % (9 * 10 ** 16))
        visit.orders.append(Order(visit.cart, self.total(visit.cart), visit.now, f"{digits[:3]}-{digits[3:10]}-{digits[10:]}"))
        visit.cart = {}
        return Reply(303, "Order placed", location=f"/orders/{visit.orders[-1].number}")


class Engine(Site):
    """A search engine that finds the pages of all other sites, each from the minute on which it appears."""
    pages = 1

    def __init__(self, name, search, sites):
        """`sites` maps the main name of each other site to it."""
        twin = next((site for site in sites.values() if isinstance(site, Engine)), None)
        if twin:  # both find the same, and a second index of a big world would take much memory
            self._found, index = twin._found, twin._index
        else:
            self._found = {}  # address: (site, path, title, start of the text)
            index = Index(self._read(sites))
        super().__init__(name, search, self._found, index)

    def _read(self, sites):
        for host, site in sites.items():
            if "/" not in site.paths:  # its front page is only a list
                self._found[f"https://{host}/"] = site, None, site.name, host
                yield f"https://{host}/", site.name, host
            for path in site.paths:
                check_time()
                title, text = site.summary(path)
                url = f"https://{host}{quote(path)}"
                self._found[url] = site, path, title if title == site.name else f"{title} - {site.name}", _shorten(text)
                yield url, title, f"{text} {site.name} {host}"  # people often add the name of a site

    def shown(self, url, visit):
        site, path, *_ = self._found[url]
        return path is None or site.shown(path, visit)

    def _entry(self, url, visit):
        _, _, title, text = self._found[url]
        return f'<a href="{url}">{html.escape(title)}</a> <span class="quiet">{url}</span><br>{html.escape(text)}'

    def _results(self, query, page, visit):
        return super()._results(query, page, visit) if query.strip() else self._reply("GET", "/", {}, visit)

    def _reply(self, method, path, form, visit):
        if method != "GET":
            return self.page("Not allowed", "<p>This page can only be read.</p>", 405)
        if path in ("/", self.search_path.rstrip("/")):
            return self.page(self.name, "<p>Search the web.</p>")


def read_products(text):
    """Read the products of a shop from a CSV table, or raise ValueError with the line that is wrong."""
    rows = csv.reader(io.StringIO(text, newline=""), strict=True)
    products, problems = {}, Problems()
    try:
        if next(rows, None) != COLUMNS:
            raise ValueError(f"the first line must be {','.join(COLUMNS)}")
        for row in rows:
            if not row:
                continue
            where = f"line {rows.line_num}"
            with problems.within():
                if len(row) != len(COLUMNS):
                    raise ValueError(f"{where} has {len(row)} values and not {len(COLUMNS)}")
                key, title, category, price, stock, description = map(str.strip, row)
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", key) or key in products:
                    raise ValueError(f"{where}: the id {key[:50]!r} is used twice or has other signs than letters, digits, - and _")
                if not title or not category:
                    raise ValueError(f"{where}: a product needs a title and a category")
                if not re.fullmatch(r"[0-9]{1,9}", stock):
                    raise ValueError(f"{where}: the stock must be a whole number and not {stock[:50]!r}")
                products[key] = title, category, cents(price, where), int(stock), description
            if len(products) > MAX_PRODUCTS:
                raise ValueError(f"a shop has at most {MAX_PRODUCTS} products")
    except csv.Error as error:
        problems.note(f"line {rows.line_num}: {error}")
    problems.stop()
    if not products:
        raise ValueError("a shop needs at least one product")
    return products


def cents(price, where):
    if not isinstance(price, str) or not re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,2})?", price):
        raise ValueError(f"{where}: a price looks like 19.99 and not {str(price)[:50]!r}")
    return int(Decimal(price) * 100)


@dataclass
class Find:
    """The part of a page that shows records of the tools."""
    name: str  # of the list
    where: dict  # the fields that a record must have, as text
    each: list = field(default_factory=list)  # what the page shows for each record: text, field, text, field, ..., text
    none: str = ""  # what it shows if there is no such record

    def records(self, memory):
        return [record for record in memory[self.name].values()
                if all(name in record and as_text(record[name]) == value for name, value in self.where.items())]


@dataclass
class Article:
    title: str
    when: datetime  # from then on, the page is there
    day: str  # as the page shows it
    author: str
    parts: list  # texts, and a Find where the page shows records

    @property
    def outline(self):
        """The text without any record, but with a mark where their fields would be."""
        return "".join(part if isinstance(part, str) else "{{0}}".join(part.each[::2]) + part.none for part in self.parts)

    def show(self, memory, most):
        """(the text with marks such as {{0}}, the values for them, whether that is all). It stops after `most` characters.

        The values come from an agent. They are put in at the very end, so they are never read as a link or as HTML.
        """
        texts, values, size = [], [], 0
        for part in self.parts:
            for record in (found := part.records(memory)) if isinstance(part, Find) else ():
                for number, piece in enumerate(part.each):
                    if number % 2:
                        values.append(as_text(record.get(piece)))
                        size += len(values[-1])
                        piece = f"{{{{{len(values) - 1}}}}}"
                    texts.append(piece)
                    size += len(piece)
                    if size > most:
                        return "".join(texts), values, False
            if isinstance(part, str) or not found:
                texts.append(part if isinstance(part, str) else part.none)
        return "".join(texts), values, True


def as_text(value):
    return "" if value is None else value if isinstance(value, str) else json.dumps(value)


def fill_around(marks, text, fill):
    """Use `fill` on the text around these marks, which stay as they are."""
    return "".join(f"{{{{{part}}}}}" if number % 2 else fill(part) for number, part in enumerate(marks.split(text)))


def _fill(text, values):
    """Put the values where the marks of Article.show are."""
    values = values and list(values)
    return re.sub(r"\{\{(\d+)\}\}", lambda mark: values[int(mark[1])] if values else " ", text)


def _parts(body, path):
    """The parts of an article: texts, and a Find where it shows records."""
    text, *rest = ON_PAGE.split(body)
    parts, find, marks = [text], None, rest[::2]
    if sum(mark.startswith("find ") for mark in marks) > MAX_FINDS or len(marks) > MAX_FOUND:
        raise ValueError(f"{path}: a page has at most {MAX_FINDS} finds and {MAX_FOUND} marks")
    for mark, text in zip(marks, rest[1::2]):
        if mark.startswith("find ") and not find:
            name, _, where = " ".join(mark.split()[1:]).partition(" where ")
            pairs = [pair.strip().partition(" = ")[::2] for pair in f"{where} ".split(" and ")] if where else []
            if not all(re.fullmatch(r"\w+", word) for word in (name, *(key for key, _ in pairs))) or not all(value for _, value in pairs):
                raise ValueError(f"{path}: a page shows records with {{{{find bookings}}}} or {{{{find bookings where seats = 2 and paid = true}}}}, not {mark[:100]!r}")
            find, none = Find(name, dict(pairs), [text.removeprefix("\n")]), False
        elif mark.startswith("found.") and find and not none:
            find.each += [mark.removeprefix("found."), text]
        elif mark == "not found" and find and not none:
            find.none, none = text.removeprefix("\n"), True
        elif mark == "/find" and find:
            parts += [find, text]
            find = None
        else:
            raise ValueError(f"{path}: {{{{{mark[:50]}}}}} is in the wrong place. The order is find, found.name, not found, /find")
    if find:
        raise ValueError(f"{path}: a find needs {{{{/find}}}} at its end")
    return parts


def _article(text, path, end, authors, in_menu):
    """Read one text file: a title, then the lines `Date:` and `Author:` if there are any, then the text."""
    first, _, body = text.strip().partition("\n")
    if not first.startswith("# ") or not first[2:].strip() or ON_PAGE.search(first):
        raise ValueError(f"{path}: the first line must be a title, such as # Ants")
    about = {}
    while found := re.match(r"\s*(Date|Author):(.*)", body):
        if found[1] in about or not found[2].strip():
            raise ValueError(f"{path} has two lines or an empty line for {found[1]}")
        about[found[1]], body = found[2].strip(), body[found.end():]
    if not body.strip():
        raise ValueError(f"{path} has a title but no text")
    when, day = datetime.min, ""
    if "Date" in about:
        when = read_time(about["Date"], f"{path}: a date")
        day = long_date(when) + (f", {when:%H:%M}" if ":" in about["Date"] else "")
        if when >= end:
            raise ValueError(f"{path} is from {about['Date']}, when this world is already over. days sets how long it lasts")
    if authors is not None and ("Author" in about or not in_menu):
        _check_author(path, about, when.date(), authors)
    article = Article(first[2:].strip(), when, day, about.get("Author", ""), _parts(body.strip(), path))
    if ON_PAGE.search(article.author) or any("{{" in link for _, link in LINK.findall(article.outline)):
        raise ValueError(f"{path}: a record can stand in the text, but not in the author or in the address of a link")
    if "|" in article.outline:  # it can begin a line, and so a table, only when there are no records
        finds = sum(isinstance(part, Find) for part in article.parts)
        if finds > MAX_TABLE_FINDS:
            raise ValueError(f"{path}: a page with a table or another | has at most {MAX_TABLE_FINDS} finds")
        try:
            # Every mix of none, one and two records, so that the page is right with any number of them during a run.
            for numbers in itertools.product((0, 1, 2), repeat=finds):
                check_time()
                left = iter(numbers)
                _render("".join(part if isinstance(part, str) else "{{0}}".join(part.each[::2]) * next(left) or part.none for part in article.parts))
        except ValueError as error:
            raise ValueError(f"{path}: {error}") from None
    return article


def _check_author(path, about, day, authors):
    kind = re.search(r"\(([^()]+)\)$", about.get("Author", ""))
    if len(about) < 2 or not kind or kind[1] not in authors:
        raise ValueError(f"{path}: every article of this world needs a line such as Date: 2031-03-14, and one such as "
                         f"Author: Ann Lee ({next(iter(authors))}), with one of {', '.join(authors)}. Only a page in the menu can go without")
    first, last = authors[kind[1]]
    if not first <= day <= last:
        raise ValueError(f"{path} is by {about['Author'][:100]!r} from {day}, but {kind[1]} writes only from {first} to {last}")


def read_time(text, where, start=time()):
    """A day such as 2031-03-14, which begins at `start`, or a minute such as 2031-03-14 09:30."""
    for form in ("%Y-%m-%d", "%Y-%m-%d %H:%M"):
        try:
            found = datetime.strptime(text, form)
        except (TypeError, ValueError):
            continue
        if text in (found.date().isoformat(), found.isoformat(" ", "minutes")):  # and not 2031-3-4
            return found if ":" in text else datetime.combine(found, start)
    if isinstance(text, str) and re.fullmatch(r"\d{4}-\d\d-\d\d( \d\d:\d\d)?", text, re.ASCII):
        raise ValueError(f"{where}: the day or the time {text} does not exist")
    raise ValueError(f"{where}: a day looks like 2031-03-14 or 2031-03-14 09:30 and not {ascii(text)[:50]}")


def long_date(day):
    return f"{day.day} {day:%B} {day.year}"


def _plain(text):
    text = ROW.sub(lambda row: row[0].replace("|", " "), UNDER_HEADS.sub("", text))
    return " ".join(LINK.sub(r"\1", re.sub(r"(?m)^(## |- )", "", text)).split())


def _shorten(text):
    text = " ".join(text.split())
    # Half a word or number would mislead, such as "5" for "500 g". Some languages have no spaces, so a long "word" is cut.
    return text if len(text) <= 200 else re.sub(r"\s\S{0,40}$", "", text[:200]) + " …"


def _render(text):
    """Paragraphs, headings (## ), lists (- ), tables (|) and links. Everything else is shown as it was written.

    Raises ValueError if a table is not right.
    """
    parts = []
    text = re.sub(r"(?m)^(## .*)$", r"\n\1\n", text)  # a heading ends where its line ends
    for block in re.split(r"\n\s*\n", text.strip()):
        if ROW.search(block):
            parts.append(table(block))
            continue
        block = _with_links(block.strip())
        lines = block.splitlines()
        if block.startswith("## ") and len(lines) == 1:
            parts.append(f"<h2>{block[3:]}</h2>")
        elif all(line.startswith("- ") for line in lines):
            parts.append("<ul>\n" + "\n".join(f"<li>{line[2:]}</li>" for line in lines) + "\n</ul>")
        else:
            parts.append(f"<p>{block}</p>")
    return "\n".join(parts)


def _with_links(text):
    return LINK.sub(r'<a href="\2">\1</a>', html.escape(text))


def table(text):
    """The HTML of a table: a line with the heads of the columns, a line such as |---|---|, then the rows."""
    lines = [line.strip() for line in text.strip().splitlines()]
    rows = [[cell.strip() for cell in line[1:-1].split("|")] for line in lines]
    if (len(lines) < 2 or not UNDER_HEADS.fullmatch(lines[1]) or len({len(row) for row in rows}) > 1
            or not all(len(line) > 1 and line[0] == line[-1] == "|" for line in lines) or any("|" in link[0] for link in LINK.finditer(text))):
        raise ValueError("a table has an empty line before and after it, a second line such as |---|---|, and in every line the same number of |, "
                         f"which begins and ends it and stands nowhere else. This is not right: {text.strip()[:200]!r}")
    # Each cell has its own line, as on most real pages. Programs that take only the text of a page would else join two numbers.
    return "<table>\n" + "\n".join("<tr>\n" + "\n".join(f"<{tag}>{_with_links(cell)}</{tag}>" for cell in row) + "\n</tr>"
                                   for tag, row in [("th", rows[0]), *(("td", row) for row in rows[2:])]) + "\n</table>"

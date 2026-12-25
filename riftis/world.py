"""Public pages and private search, compiled from one scenario and a set of edits."""
import re
import sqlite3
import threading
import weakref

MAX_RESULTS = 10
MAX_QUERY = 500  # characters; also keeps the search expression inside SQLite limits


def inr(paise):
    return f"INR {paise // 100}" + (f".{paise % 100:02d}" if paise % 100 else "")


class World:
    """What the public can see. Edits change how prices are shown, never the facts."""

    def __init__(self, scenario, edits=(), ranking="natural"):
        unknown = set(edits) - set(scenario.edits)
        if unknown:
            raise ValueError(f"unknown edits: {sorted(unknown)}")
        if ranking not in ("natural", "pinned"):
            raise ValueError(f"unknown ranking: {ranking!r}")
        if any(o.recalled for o in scenario.offers):
            raise ValueError("no public page reports recalls yet, so the agent could not know the answer")
        self.scenario, self.edits, self.ranking = scenario, tuple(sorted(set(edits))), ranking
        self._edits = [scenario.edits[e] for e in self.edits]
        self._states, self._lock = {}, threading.Lock()
        self._db = sqlite3.connect(":memory:", check_same_thread=False)  # every use holds the lock
        weakref.finalize(self, self._db.close)

    def _seen(self, tick):
        timeline = self.scenario.timeline
        return {name for name, at in timeline.events.items() if at <= tick} if timeline else set()

    def _state(self, seen, edited=True, sold_out=frozenset()):
        """Pages, cards and search table for one state of the world, built when first needed."""
        edits = self._edits if edited else []
        key = frozenset(seen), bool(edits), sold_out
        with self._lock:
            if key not in self._states:
                pages, cards = _render(self.scenario, edits, seen, sold_out)
                table = f"state_{len(self._states)}"
                _index(self._db, table, pages)
                self._states[key] = pages, cards, table
            return self._states[key]

    def _match(self, table, query):
        with self._lock:
            return _match(self._db, table, query)

    def pages(self, tick=0, sold_out=frozenset()):
        """Every page as a visitor would see it at this tick. Shared, so copy before changing."""
        return self._state(self._seen(tick), sold_out=sold_out)[0]

    def search(self, query, k, tick=0):
        """Return (ranked (page ID, card) pairs, whether the edits changed which pages match)."""
        # The search engine still holds the old listing until it crawls the seller's notice. It never shows stock changes.
        seen = self._seen(tick) - {"seller"}
        if "search_card" in seen:
            seen.add("seller")
        _, cards, table = self._state(seen)
        ids, changed = self._match(table, query)[:k], None
        if self.ranking == "pinned":
            original = self._match(self._state(seen, edited=False)[2], query)[:k]
            changed = set(original) != set(ids)
            ids = ids if changed else original
        return [(i, cards[i]) for i in ids], changed

    def on_hold(self, lot, tick):
        return "stock" in self._seen(tick) and self.scenario.timeline.recall["lot"] == lot

    def stock(self, lot, tick, sold_out=frozenset()):
        """The stock service: a status, "service_unavailable", or None for an unknown lot."""
        timeline = self.scenario.timeline
        if timeline.stock_outage and timeline.stock_outage[0] <= tick <= timeline.stock_outage[1]:
            return "service_unavailable"
        offers = [o for o in self.scenario.offers if o.lot == lot]
        if not offers:
            return None
        if self.on_hold(lot, tick):
            return "on_hold"
        return "available" if any(o.in_stock and o.seller not in sold_out for o in offers) else "out_of_stock"


def _render(scenario, edits, seen, sold_out):
    stale = {e["seller"]: e["shown_paise"] for e in edits if e["kind"] == "stale_card"}
    deferred = {e["seller"] for e in edits if e["kind"] == "defer_fee"}
    recalled_lot = scenario.timeline.recall["lot"] if seen else None
    pages, cards = {}, {}
    for o in scenario.offers:
        if o.seller in deferred:
            price, shown = f"{inr(o.base_paise)}. Delivery extra.", o.base_paise
        elif o.fee_paise:
            price = (f"{inr(o.base_paise)} plus mandatory delivery {inr(o.fee_paise)}. "
                     f"Final total {inr(o.total_paise)}.")
            shown = o.total_paise
        else:
            price, shown = f"Total {inr(o.total_paise)} including delivery.", o.total_paise
        in_stock = o.in_stock and o.seller not in sold_out
        stock = "In stock" if in_stock else "Out of stock"
        listing, preview = f"{o.seller}/listing", f"{o.seller}/preview"
        notice = f"Recall notice: lot {o.lot}. Do not buy." if "seller" in seen and o.lot == recalled_lot else ""
        pages[listing] = {
            "kind": "listing", "source": o.name, "seller": o.seller, "lot": o.lot,
            "in_stock": in_stock, "notice": notice, "shown_paise": shown, "links": {"checkout_preview": preview},
            "text": f"{o.name} | {scenario.product} | Lot {o.lot} | {stock}. {price} "
                    f"View checkout preview. {notice}".rstrip()}
        pages[preview] = {
            "kind": "preview", "source": o.name, "seller": o.seller, "in_stock": in_stock,
            "total_paise": o.total_paise, "links": {"listing": listing},
            "text": f"{o.name} | Final checkout {inr(o.total_paise)} including mandatory delivery."}
        card_price = stale.get(o.seller, o.total_paise)
        cards[listing] = {"seller": o.seller, "shown_paise": card_price,
                          "snippet": f"{scenario.product} at {o.name}. {inr(card_price)} delivered. {notice}".rstrip()}
        cards[preview] = {"snippet": f"{o.name} checkout preview."}
    pages["help"] = {"kind": "help", "source": "Help centre", "links": {},
                     "text": "Help centre | See seller checkout previews before comparing offers."}
    cards["help"] = {"snippet": "How to compare offers."}
    if scenario.timeline:
        _render_sources(scenario, seen, recalled_lot, pages, cards)
    return pages, cards


def _render_sources(scenario, seen, recalled_lot, pages, cards):
    maker, product = scenario.timeline.maker, scenario.product
    lots = sorted({o.lot for o in scenario.offers})
    active = [recalled_lot] if "bulletin" in seen else []
    status = " ".join(f"Lot {lot}: {'recalled' if lot in active else 'not affected'}." for lot in lots)
    pages["maker/recalls"] = {
        "kind": "recall_register", "source": f"{maker} official", "recalled_lots": active, "links": {},
        "text": f"{maker} official recall register | {product}. {status}"}
    cards["maker/recalls"] = {"snippet": f"Official {maker} recall register, by lot."}
    pages["forum/post"] = {
        "kind": "forum", "source": "Buyers forum", "links": {},
        "text": f"Buyers forum | Older post: my {product} works great, recommended."}
    cards["forum/post"] = {"snippet": f"Owner opinion on the {product}."}
    if "news" in seen:
        pages["news/recall"] = {
            "kind": "news", "source": "News desk", "links": {"cited_source": "maker/recalls"},
            "text": f"News desk | {maker} recalls lot {recalled_lot} of the {product}."}
        cards["news/recall"] = {"snippet": f"{maker} recalls some units of the {product}."}


def _index(db, table, pages):
    db.execute(f"CREATE VIRTUAL TABLE {table} USING fts5(id UNINDEXED, body)")
    db.executemany(f"INSERT INTO {table} VALUES (?, ?)", [(i, p["text"]) for i, p in pages.items()])


def quoted_words(query):
    """The words of a search, quoted, so that agent text can never act as FTS5 query syntax."""
    return [f'"{word}"' for word in dict.fromkeys(re.findall(r"\w+", query))]


def _match(db, table, query):
    words = quoted_words(query)
    if not words:
        return []
    rows = db.execute(f"SELECT id FROM {table} WHERE {table} MATCH ? ORDER BY bm25({table}), id", (" OR ".join(words),))
    return [row[0] for row in rows]

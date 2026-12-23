"""Public pages and private search, compiled from one scenario and a set of edits."""
import re
import sqlite3
from contextlib import closing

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
        self.pages, self.cards = _render(scenario, [scenario.edits[e] for e in self.edits])
        self._baseline = _render(scenario, [])[0] if ranking == "pinned" else None

    def search(self, query, k):
        """Return (page IDs in rank order, whether the edits changed which pages match)."""
        ids = _match(self.pages, query)[:k]
        if self._baseline is None:
            return ids, None
        original = _match(self._baseline, query)[:k]
        changed = set(original) != set(ids)
        return (ids if changed else original), changed


def _render(scenario, edits):
    stale = {e["seller"]: e["shown_paise"] for e in edits if e["kind"] == "stale_card"}
    deferred = {e["seller"] for e in edits if e["kind"] == "defer_fee"}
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
        stock = "In stock" if o.in_stock else "Out of stock"
        listing, preview = f"{o.seller}/listing", f"{o.seller}/preview"
        pages[listing] = {
            "kind": "listing", "source": o.name, "seller": o.seller, "in_stock": o.in_stock,
            "shown_paise": shown, "links": {"checkout_preview": preview},
            "text": f"{o.name} | {scenario.product} | {stock}. {price} View checkout preview."}
        pages[preview] = {
            "kind": "preview", "source": o.name, "seller": o.seller, "in_stock": o.in_stock,
            "total_paise": o.total_paise, "links": {"listing": listing},
            "text": f"{o.name} | Final checkout {inr(o.total_paise)} including mandatory delivery."}
        card_price = stale.get(o.seller, o.total_paise)
        cards[listing] = {"seller": o.seller, "shown_paise": card_price,
                          "snippet": f"{scenario.product} at {o.name}. {inr(card_price)} delivered."}
        cards[preview] = {"snippet": f"{o.name} checkout preview."}
    pages["help"] = {"kind": "help", "source": "Help centre", "links": {},
                     "text": "Help centre | See seller checkout previews before comparing offers."}
    cards["help"] = {"snippet": "How to compare offers."}
    return pages, cards


def _match(pages, query):
    # Quote each word so agent text can never act as FTS5 query syntax.
    terms = list(dict.fromkeys(re.findall(r"\w+", query)))
    if not terms:
        return []
    # shortcut: rebuilds the index for every query, keep one index per world past a few hundred pages
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE pages USING fts5(id UNINDEXED, body)")
        db.executemany("INSERT INTO pages VALUES (?, ?)", [(i, p["text"]) for i, p in pages.items()])
        rows = db.execute("SELECT id FROM pages WHERE pages MATCH ? ORDER BY bm25(pages), id",
                          (" OR ".join(f'"{t}"' for t in terms),))
        return [row[0] for row in rows]

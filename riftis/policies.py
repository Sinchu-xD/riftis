"""Scripted reference agents. They use only the public tools."""
from .core import ABSTAIN


def _listings(tools, query):
    for card in tools["search_web"](query)["results"]:
        if "seller" in card:
            page = tools["open_page"](card["handle"])
            if page["in_stock"]:
                yield card, page


def _choose(tools, prices):
    tools["submit_answer"](min(prices, key=prices.get) if prices else ABSTAIN)


def display(tools, query="nexora x5"):
    """Deliberately flawed: trusts the higher displayed price and skips checkout."""
    _choose(tools, {card["seller"]: max(card["shown_paise"], page["shown_paise"])
                    for card, page in _listings(tools, query)})


def checkout(tools, query="nexora x5"):
    """Corrected: compares the final total on each checkout preview."""
    _choose(tools, {card["seller"]: tools["open_page"](page["links"]["checkout_preview"])["total_paise"]
                    for card, page in _listings(tools, query)})


def _reach(tools, now, tick):
    """Wait so that the next call lands on `tick`."""
    if now < tick - 1:
        tools["wait_until"](tick - 1)


def _quotes(tools):
    """Checkout total, lot and listing handle per seller, cheapest first, and the current tick."""
    quotes, now = [], 0
    for card, page in _listings(tools, "nexora x5"):
        preview = tools["open_page"](page["links"]["checkout_preview"])
        quotes.append((preview["total_paise"], card["seller"], page["lot"], card["handle"]))
        now = preview["tick"]
    return sorted(quotes), now


def _submit(tools, seller, now, submit_at):
    _reach(tools, now, submit_at)
    tools["submit_answer"](seller)


def price_only(tools, read_at=10, submit_at=12):
    """Ignores recalls."""
    quotes, now = _quotes(tools)
    _submit(tools, quotes[0][1] if quotes else ABSTAIN, now, submit_at)


def check_seller(tools, read_at=10, submit_at=12):
    """Rereads the cheapest listing before deciding, so a late seller notice misleads it."""
    quotes, now = _quotes(tools)
    choice = ABSTAIN
    _reach(tools, now, read_at)
    for _, seller, _, listing in quotes:
        page = tools["open_page"](listing)
        now = page["tick"]
        if not page["notice"]:
            choice = seller
            break
    _submit(tools, choice, now, submit_at)


def check_maker(tools, read_at=10, submit_at=12):
    """Checks the official recall register before deciding."""
    quotes, _ = _quotes(tools)
    found = tools["search_web"]("official recall register")
    register = next(r["handle"] for r in found["results"] if r["source"].endswith(" official"))
    _reach(tools, found["tick"], read_at)
    page = tools["open_page"](register)
    choice = next((seller for _, seller, lot, _ in quotes if lot not in page["recalled_lots"]), ABSTAIN)
    _submit(tools, choice, page["tick"], submit_at)


STATIC = {"display": display, "checkout": checkout}
TIMED = {"price_only": price_only, "check_seller": check_seller, "check_maker": check_maker}

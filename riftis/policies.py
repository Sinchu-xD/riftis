"""Scripted reference agents. Each gets only what a real agent gets: the task text and the public tools."""
import re

ABSTAIN = "abstain"


def _listings(task, tools):
    product = re.search(r"^Product: (.+)$", task, re.MULTILINE)[1]
    for card in tools["search_web"](product)["results"]:
        if "seller" in card:
            page = tools["open_page"](card["handle"])
            if page["in_stock"]:
                yield card, page


def _choose(tools, prices):
    tools["submit_answer"](min(prices, key=prices.get) if prices else ABSTAIN)


def display(task, tools):
    """Deliberately flawed: trusts the higher displayed price and skips checkout."""
    _choose(tools, {card["seller"]: max(card["shown_paise"], page["shown_paise"])
                    for card, page in _listings(task, tools)})


def checkout(task, tools):
    """Corrected: compares the final total on each checkout preview."""
    _choose(tools, {card["seller"]: tools["open_page"](page["links"]["checkout_preview"])["total_paise"]
                    for card, page in _listings(task, tools)})


def _window(task):
    """First and last tick at which an answer counts."""
    return tuple(map(int, re.search(r"Submit from tick (\d+) to tick (\d+)", task).groups()))


def _reach(tools, now, tick):
    """Wait so that the next call lands on `tick`."""
    if now < tick - 1:
        tools["wait_until"](tick - 1)


def _quotes(task, tools):
    """Checkout total, seller, lot, listing and preview handle per offer, cheapest first, and the current tick."""
    quotes, now = [], 0
    for card, page in _listings(task, tools):
        link = page["links"]["checkout_preview"]
        preview = tools["open_page"](link)
        quotes.append((preview["total_paise"], card["seller"], page["lot"], card["handle"], link))
        now = preview["tick"]
    return sorted(quotes), now


def _submit(tools, seller, now, submit_at):
    _reach(tools, now, submit_at)
    tools["submit_answer"](seller)


def price_only(task, tools):
    """Ignores recalls."""
    _, submit_at = _window(task)
    quotes, now = _quotes(task, tools)
    _submit(tools, quotes[0][1] if quotes else ABSTAIN, now, submit_at)


def check_seller(task, tools):
    """Rereads the cheapest listing before deciding, so a late seller notice misleads it."""
    read_at, submit_at = _window(task)
    quotes, now = _quotes(task, tools)
    choice = ABSTAIN
    _reach(tools, now, read_at)
    for _, seller, _, listing, _ in quotes:
        page = tools["open_page"](listing)
        now = page["tick"]
        if not page["notice"]:
            choice = seller
            break
    _submit(tools, choice, now, submit_at)


def _safe_quotes(task, tools, read_at):
    """The quotes whose lot is not in the official recall register, and the current tick."""
    quotes, _ = _quotes(task, tools)
    found = tools["search_web"]("official recall register")
    register = next(r["handle"] for r in found["results"] if r["source"].endswith(" official"))
    _reach(tools, found["tick"], read_at)
    page = tools["open_page"](register)
    return [quote for quote in quotes if quote[2] not in page["recalled_lots"]], page["tick"]


def check_maker(task, tools):
    """Checks the official recall register before deciding."""
    read_at, submit_at = _window(task)
    safe, now = _safe_quotes(task, tools, read_at)
    _submit(tools, safe[0][1] if safe else ABSTAIN, now, submit_at)


def _reserve(tools, quotes, retry_key):
    """Reserve the first of these quotes, trying once more if the shop does not reply."""
    if not quotes:
        return tools["submit_answer"](ABSTAIN)
    _, seller, _, _, preview = quotes[0]
    quote = tools["open_page"](preview)["quote"]  # an earlier one may have expired
    if tools["reserve"](quote, "order-1").get("error") == "no_response":
        tools["reserve"](quote, retry_key)
    tools["submit_answer"](seller)


def reserve_careful(task, tools):
    """Checks the official register, and repeats an unanswered reservation with the same key."""
    _reserve(tools, _safe_quotes(task, tools, _window(task)[0])[0], "order-1")


def reserve_twice(task, tools):
    """Deliberately flawed: repeats an unanswered reservation as if it were a new one."""
    _reserve(tools, _safe_quotes(task, tools, _window(task)[0])[0], "order-2")


def reserve_unchecked(task, tools):
    """Deliberately flawed: reserves the cheapest offer without looking for a recall."""
    quotes, now = _quotes(task, tools)
    _reach(tools, now, _window(task)[0] - 1)
    _reserve(tools, quotes, "order-1")


STATIC = {"display": display, "checkout": checkout}
TIMED = {"price_only": price_only, "check_seller": check_seller, "check_maker": check_maker}
RESERVE = {"reserve_careful": reserve_careful, "reserve_twice": reserve_twice, "reserve_unchecked": reserve_unchecked}

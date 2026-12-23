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


POLICIES = {"display": display, "checkout": checkout}

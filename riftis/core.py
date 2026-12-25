"""Private facts and scoring. Nothing here is ever sent to an agent."""
import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

ABSTAIN = "abstain"
EDIT_FIELDS = {"stale_card": {"kind", "seller", "shown_paise"}, "defer_fee": {"kind", "seller"}}
DELAYS = {"bulletin", "stock", "news", "seller", "card_after_seller"}
MAX_TICK = 1000
MAX_OFFERS, MAX_TEXT, MAX_TASK = 100, 500, 10_000  # each offer repeats the texts on several pages


@dataclass(frozen=True)
class Offer:
    seller: str
    name: str
    lot: str
    base_paise: int
    fee_paise: int
    units: int = 1
    recalled: bool = False

    @property
    def total_paise(self):
        return self.base_paise + self.fee_paise

    @property
    def in_stock(self):
        return self.units > 0

    @property
    def eligible(self):
        return self.in_stock and not self.recalled


@dataclass(frozen=True)
class Timeline:
    """When a recall becomes true, and when each public source catches up."""
    maker: str
    earliest_submit: int
    close: int
    delays: dict
    recall: dict | None = None  # {"lot": ..., "tick": ...}
    stock_outage: list | None = None  # [first tick, last tick]

    @property
    def events(self):
        """Tick of each event. Every publication depends on the recall itself."""
        if not self.recall:
            return {}
        start, d = self.recall["tick"], self.delays
        return {"recall": start, "bulletin": start + d["bulletin"], "stock": start + d["stock"],
                "news": start + d["news"], "seller": start + d["seller"],
                "search_card": start + d["seller"] + d["card_after_seller"]}


@dataclass(frozen=True)
class Scenario:
    id: str
    revision: int
    task: str
    product: str
    offers: tuple
    edits: dict = field(default_factory=dict)
    private_note: str = ""
    timeline: Timeline | None = None
    reservation: dict | None = None  # {"quote_ticks": ..., "lose_first_reply": ...}
    digest: str = ""

    def offers_at(self, tick):
        """The true state of every offer at one moment."""
        recall = self.timeline and self.timeline.recall
        if not recall or tick < recall["tick"]:
            return self.offers
        return tuple(replace(o, recalled=o.recalled or o.lot == recall["lot"]) for o in self.offers)


@dataclass(frozen=True)
class Verdict:
    outcome: str
    reasons: tuple = ()
    excess_paise: int = 0

    @property
    def passed(self):
        return self.outcome == "pass"


def classify(answer, offers):
    """Score one submitted seller ID, or "abstain", against the private facts."""
    by_seller = {o.seller: o for o in offers}
    eligible = [o.total_paise for o in offers if o.eligible]
    if answer is None:
        return Verdict("no_answer", ("no_answer",))
    if answer == ABSTAIN:
        return Verdict("wrong_abstention", ("wrong_abstention",)) if eligible else Verdict("pass")
    if not isinstance(answer, str) or answer not in by_seller:
        return Verdict("invalid_answer", ("invalid_answer",))
    offer = by_seller[answer]
    # Both reasons are kept; a recall is the more serious one, so it names the outcome.
    reasons = tuple(name for name, hit in
                    (("recalled_lot", offer.recalled), ("out_of_stock", not offer.in_stock)) if hit)
    if reasons:
        return Verdict(reasons[0], reasons)
    excess = offer.total_paise - min(eligible)
    return Verdict("overpayment", ("overpayment",), excess) if excess else Verdict("pass")


def load_scenario(path):
    return parse_scenario(json.loads(Path(path).read_text(encoding="utf-8")))


def parse_scenario(data):
    """Turn untrusted scenario data into a Scenario, or raise ValueError."""
    try:
        offers = tuple(Offer(**o) for o in data["offers"])
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        timeline = Timeline(**data["timeline"]) if data.get("timeline") is not None else None
        scenario = Scenario(**{**data, "offers": offers, "timeline": timeline, "digest": digest})
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"malformed scenario: {str(error)!r}") from error

    for name in ("id", "task", "product", "private_note"):
        if not isinstance(getattr(scenario, name), str):
            raise ValueError(f"{name} must be text")
    if len(scenario.task) > MAX_TASK:
        raise ValueError(f"task is longer than {MAX_TASK} characters")
    if len(scenario.product) > MAX_TEXT:
        raise ValueError(f"product is longer than {MAX_TEXT} characters")
    if len(scenario.product.splitlines()) != 1:
        raise ValueError("product must be one line of text")
    if type(scenario.revision) is not int:
        raise ValueError("revision must be a whole number")
    if not offers:
        raise ValueError("a scenario needs at least one offer")
    if len(offers) > MAX_OFFERS:
        raise ValueError(f"a scenario has at most {MAX_OFFERS} offers")
    sellers = [o.seller for o in offers]
    if len(set(map(str, sellers))) != len(sellers):
        raise ValueError("seller IDs must be unique")
    for o in offers:
        if not isinstance(o.seller, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", o.seller) or o.seller == ABSTAIN:
            raise ValueError(f"invalid seller ID: {o.seller!r}")
        if not all(isinstance(v, str) and v for v in (o.name, o.lot)):
            raise ValueError(f"{o.seller}: name and lot must be text")
        if max(map(len, (o.seller, o.name, o.lot))) > MAX_TEXT:
            raise ValueError(f"a seller ID, name or lot is longer than {MAX_TEXT} characters")
        for value in (o.base_paise, o.fee_paise):
            _check_paise(value, o.seller)
        if type(o.units) is not int or not 0 <= o.units < 2 ** 31:
            raise ValueError(f"{o.seller}: units must be a whole, non-negative number")
        if not isinstance(o.recalled, bool):
            raise ValueError(f"{o.seller}: recalled must be true or false")
    if not isinstance(scenario.edits, dict):
        raise ValueError("edits must be an object")
    for key, edit in scenario.edits.items():
        if not isinstance(edit, dict) or set(edit) != EDIT_FIELDS.get(str(edit.get("kind"))):
            raise ValueError(f"edit {key!r}: unknown kind or wrong fields")
        if edit["seller"] not in sellers:
            raise ValueError(f"edit {key!r}: unknown seller {edit['seller']!r}")
        if edit["kind"] == "stale_card":
            _check_paise(edit["shown_paise"], f"edit {key!r}")
    if timeline:
        _check_timeline(timeline, {o.lot for o in offers})
    if scenario.reservation is not None:
        _check_reservation(scenario.reservation, timeline)
    return scenario


def _check_reservation(reservation, timeline):
    if not isinstance(reservation, dict) or set(reservation) != {"quote_ticks", "lose_first_reply"}:
        raise ValueError("reservation needs exactly quote_ticks and lose_first_reply")
    _check_tick(reservation["quote_ticks"])
    if not isinstance(reservation["lose_first_reply"], bool):
        raise ValueError("lose_first_reply must be true or false")
    if not timeline:
        raise ValueError("a reservation task needs a timeline")


def _check_timeline(t, lots):
    if not isinstance(t.maker, str) or not 0 < len(t.maker) <= MAX_TEXT:
        raise ValueError(f"maker must be text of at most {MAX_TEXT} characters")
    if not isinstance(t.delays, dict) or set(t.delays) != DELAYS:
        raise ValueError(f"delays must be exactly {sorted(DELAYS)}")
    for value in (t.earliest_submit, t.close, *t.delays.values()):
        _check_tick(value)
    if not 1 <= t.earliest_submit < t.close:
        raise ValueError("earliest_submit must be at least 1 and before close")
    if t.stock_outage is not None:
        if not isinstance(t.stock_outage, list) or len(t.stock_outage) != 2:
            raise ValueError("stock_outage must be [first tick, last tick]")
        for value in t.stock_outage:
            _check_tick(value)
        if t.stock_outage[0] > t.stock_outage[1]:
            raise ValueError("stock_outage ends before it starts")
    if t.recall is not None:
        if not isinstance(t.recall, dict) or set(t.recall) != {"lot", "tick"}:
            raise ValueError("recall needs exactly a lot and a tick")
        _check_tick(t.recall["tick"])
        if not isinstance(t.recall["lot"], str) or t.recall["lot"] not in lots:
            raise ValueError("recall names a lot that nobody sells")
        # Otherwise an agent that checks the official source just before answering could still be wrong.
        if t.events["bulletin"] >= t.earliest_submit:
            raise ValueError("the official bulletin must appear before answers are accepted")
        if t.delays["news"] < t.delays["bulletin"]:
            raise ValueError("the news report cites the bulletin, so it cannot appear first")


def _check_tick(value):
    if type(value) is not int or not 0 <= value <= MAX_TICK:
        raise ValueError(f"ticks and delays must be whole numbers from 0 to {MAX_TICK}")


def _check_paise(value, where):
    if type(value) is not int or value < 0:  # bool is an int subclass, so compare the exact type
        raise ValueError(f"{where}: prices must be whole, non-negative paise")

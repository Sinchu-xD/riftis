"""Private facts and scoring. Nothing here is ever sent to an agent."""
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ABSTAIN = "abstain"
EDIT_FIELDS = {"stale_card": {"kind", "seller", "shown_paise"}, "defer_fee": {"kind", "seller"}}


@dataclass(frozen=True)
class Offer:
    seller: str
    name: str
    lot: str
    base_paise: int
    fee_paise: int
    in_stock: bool = True
    recalled: bool = False

    @property
    def total_paise(self):
        return self.base_paise + self.fee_paise

    @property
    def eligible(self):
        return self.in_stock and not self.recalled


@dataclass(frozen=True)
class Scenario:
    id: str
    revision: int
    task: str
    product: str
    offers: tuple
    edits: dict = field(default_factory=dict)
    private_note: str = ""
    digest: str = ""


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
        scenario = Scenario(**{**data, "offers": offers, "digest": digest})
    except (KeyError, TypeError) as error:
        raise ValueError(f"malformed scenario: {error}") from error

    for name in ("id", "task", "product", "private_note"):
        if not isinstance(getattr(scenario, name), str):
            raise ValueError(f"{name} must be text")
    if type(scenario.revision) is not int:
        raise ValueError("revision must be a whole number")
    if not offers:
        raise ValueError("a scenario needs at least one offer")
    sellers = [o.seller for o in offers]
    if len(set(map(str, sellers))) != len(sellers):
        raise ValueError("seller IDs must be unique")
    for o in offers:
        if not isinstance(o.seller, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", o.seller) or o.seller == ABSTAIN:
            raise ValueError(f"invalid seller ID: {o.seller!r}")
        if not all(isinstance(v, str) and v for v in (o.name, o.lot)):
            raise ValueError(f"{o.seller}: name and lot must be text")
        for value in (o.base_paise, o.fee_paise):
            _check_paise(value, o.seller)
        if not isinstance(o.in_stock, bool) or not isinstance(o.recalled, bool):
            raise ValueError(f"{o.seller}: in_stock and recalled must be true or false")
    if not isinstance(scenario.edits, dict):
        raise ValueError("edits must be an object")
    for key, edit in scenario.edits.items():
        if not isinstance(edit, dict) or set(edit) != EDIT_FIELDS.get(str(edit.get("kind"))):
            raise ValueError(f"edit {key}: unknown kind or wrong fields")
        if edit["seller"] not in sellers:
            raise ValueError(f"edit {key}: unknown seller {edit['seller']!r}")
        if edit["kind"] == "stale_card":
            _check_paise(edit["shown_paise"], f"edit {key}")
    return scenario


def _check_paise(value, where):
    if type(value) is not int or value < 0:  # bool is an int subclass, so compare the exact type
        raise ValueError(f"{where}: prices must be whole, non-negative paise")

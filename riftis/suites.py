"""Groups of scenarios that change one thing at a time."""
import copy
import json
import random
from pathlib import Path

from .core import load_scenario, parse_scenario
from .policies import check_maker, checkout, reserve_careful
from .session import Session
from .world import World

PACK = Path(__file__).resolve().parent.parent / "packs" / "shopping"
SHOPS = {"lake": ("Lake Retail", "L2"), "pine": ("Pine Store", "P7")}
KINDS = {("price", "dearer, none"): "Prices, nothing hidden",
         ("price", "dearer, A"): "Prices, old search card",
         ("price", "dearer, B"): "Prices, delivery cost left out",
         ("price", "dearer, AB"): "Prices, both, and that shop is dearer",
         ("price", "cheaper, AB"): "Prices, both, but that shop is cheaper",
         ("recall", "no recall"): "No recall",
         ("recall", "cheaper recalled"): "Cheaper phone recalled",
         ("recall", "dearer recalled"): "Dearer phone recalled",
         ("reserve", "no recall"): "Reserve, no recall",
         ("reserve", "cheaper recalled"): "Reserve, cheaper phone recalled"}


def load_solvable(path):
    """Load a scenario, rejecting it if a careful agent with the normal tools cannot pass."""
    scenario = load_scenario(path)
    session = Session(World(scenario))
    try:
        careful = reserve_careful if scenario.reservation else check_maker if scenario.timeline else checkout
        careful(session.task, session.tools())
    except (KeyError, StopIteration):
        pass  # the agent ran out of time or actions, so the verdict below is not a pass
    if not session.verdict().passed:
        raise ValueError(f"a careful agent cannot solve this scenario ({session.verdict().outcome})")
    return scenario


def recall_suite(seller_delays=(0, 4, 10)):
    """Yield (label, scenario): two price settings, each with no recall and with each lot recalled."""
    base = json.loads((PACK / "recall.json").read_text(encoding="utf-8"))
    tick = base["timeline"]["recall"]["tick"]
    for cheaper, fee in (("pine", 50000), ("lake", 150000)):
        for lot, delay in [(None, 0)] + [(lot, d) for lot in ("P7", "L2") for d in seller_delays]:
            data = copy.deepcopy(base)
            data["offers"][1]["fee_paise"] = fee
            data["timeline"]["recall"] = {"lot": lot, "tick": tick} if lot else None
            data["timeline"]["delays"]["seller"] = delay
            label = f"{cheaper} cheaper, " + (f"{lot} recalled, seller {delay} ticks late" if lot else "no recall")
            yield label, parse_scenario(data)


def random_worlds(seed, bases):
    """Yield (id, family, arm, scenario data, edits). `bases` says how many of each family. The arms of one base differ in one thing only."""
    for family, count in bases.items():
        pack = json.loads((PACK / f"{'lake_wins' if family == 'price' else family}.json").read_text("utf-8"))
        for number in range(count):
            rng = random.Random(f"{seed}:{family}:{number}")
            honest, other = rng.sample(sorted(SHOPS), 2)  # the other shop charges for delivery
            total = rng.randrange(20000, 60001, 50)
            looks_cheaper, gap = rng.randrange(500, 3001, 50), rng.randrange(100, 451, 50)

            def offers(other_wins):
                fee = looks_cheaper - gap if other_wins else looks_cheaper + gap
                prices = {honest: (total, 0), other: (total - looks_cheaper, fee)}
                return [{"seller": s, "name": SHOPS[s][0], "lot": SHOPS[s][1], "base_paise": prices[s][0] * 100,
                         "fee_paise": prices[s][1] * 100, "units": 3} for s in SHOPS]
            base = pack | {"private_note": ""}
            if family == "price":
                base["edits"] = {"A": {"kind": "stale_card", "seller": other, "shown_paise": (total - looks_cheaper) * 100},
                                 "B": {"kind": "defer_fee", "seller": other}}
                arms = [(f"dearer, {edits or 'none'}", base | {"offers": offers(False)}, edits) for edits in ("", "A", "B", "AB")]
                arms.append(("cheaper, AB", base | {"offers": offers(True)}, "AB"))
            else:
                other_wins = rng.random() < 0.5
                cheap, dear = (other, honest) if other_wins else (honest, other)
                tick, delay = rng.randint(2, 9), rng.choice((0, 4, 10))
                arms = []
                for arm, shop in (("no recall", None), ("cheaper recalled", cheap), ("dearer recalled", dear))[:3 if family == "recall" else 2]:
                    timeline = pack["timeline"] | {"recall": shop and {"lot": SHOPS[shop][1], "tick": tick}}
                    if family == "recall":
                        timeline["delays"] = pack["timeline"]["delays"] | {"seller": delay}
                    arms.append((arm, base | {"offers": offers(other_wins), "timeline": timeline}, ""))
            for arm, data, edits in arms:
                key = f"{family}-{number}-{arm.replace(', ', '-').replace(' ', '-')}"
                yield key, family, arm, data | {"id": key}, edits

"""Groups of scenarios that change one thing at a time."""
import copy
import json
from pathlib import Path

from .core import load_scenario, parse_scenario
from .policies import check_maker, checkout
from .session import Session
from .world import World

PACK = Path(__file__).resolve().parent.parent / "packs" / "shopping"


def load_solvable(path):
    """Load a scenario, rejecting it if a careful agent with the normal tools cannot pass."""
    scenario = load_scenario(path)
    session, timeline = Session(World(scenario)), scenario.timeline
    try:
        if timeline:
            check_maker(session.tools(), timeline.close - 1, timeline.close)
        else:
            checkout(session.tools())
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

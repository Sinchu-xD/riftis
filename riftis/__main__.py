import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .core import load_scenario
from .policies import POLICIES
from .session import Session
from .world import World, inr

PACK = Path(__file__).resolve().parent.parent / "packs" / "shopping"


def run(scenario, edits, policy, ranking="pinned", run_id=None):
    session = Session(World(scenario, edits, ranking), run_id)
    POLICIES[policy](session.tools())
    return session


def demo():
    print(f"{'World':<12}{'Edits':<8}{'Agent':<10}{'Chose':<8}Result")
    for name, cases in (("lake_wins", ("", "A", "B", "AB")), ("pine_wins", ("",))):
        scenario = load_scenario(PACK / f"{name}.json")
        for edits in cases:
            for policy in POLICIES:
                session = run(scenario, edits, policy)
                verdict = session.verdict()
                extra = f" ({inr(verdict.excess_paise)} extra)" if verdict.excess_paise else ""
                choice = session.events[-1]["request"]["answer"]
                print(f"{name:<12}{edits or 'none':<8}{policy:<10}{choice:<8}{verdict.outcome}{extra}")


def main():
    parser = argparse.ArgumentParser(prog="riftis")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="run both scripted agents in every price world")
    one = commands.add_parser("run", help="run one scripted agent and print its trace as JSON")
    one.add_argument("scenario")
    one.add_argument("--edits", default="", help="for example AB")
    one.add_argument("--policy", choices=POLICIES, default="display")
    one.add_argument("--ranking", choices=("natural", "pinned"), default="pinned")
    args = parser.parse_args()
    if args.command == "demo":
        return demo()
    try:
        session = run(load_scenario(args.scenario), args.edits, args.policy, args.ranking)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    scenario = session.world.scenario
    print(json.dumps({"scenario": scenario.id, "revision": scenario.revision, "digest": scenario.digest,
                      "edits": session.world.edits, "ranking": session.world.ranking,
                      "policy": args.policy, "run_id": session.run_id,
                      "verdict": asdict(session.verdict()), "events": session.events}, indent=2))


if __name__ == "__main__":
    main()

import argparse
import json
from dataclasses import asdict

from .core import load_scenario
from .policies import STATIC, TIMED
from .session import Session
from .suites import PACK, load_solvable, recall_suite
from .world import World, inr


def run(scenario, edits, policy, ranking="pinned", run_id=None):
    policies = TIMED if scenario.timeline else STATIC
    if policy not in policies:
        raise ValueError(f"choose one of {', '.join(policies)} for this scenario")
    session = Session(World(scenario, edits, ranking), run_id)
    policies[policy](session.task, session.tools())
    return session


def demo():
    print(f"{'World':<12}{'Edits':<8}{'Agent':<10}{'Chose':<8}Result")
    for name, cases in (("lake_wins", ("", "A", "B", "AB")), ("pine_wins", ("",))):
        scenario = load_scenario(PACK / f"{name}.json")
        for edits in cases:
            for policy in STATIC:
                session = run(scenario, edits, policy)
                verdict = session.verdict()
                extra = f" ({inr(verdict.excess_paise)} extra)" if verdict.excess_paise else ""
                choice = session.events[-1]["request"]["answer"]
                print(f"{name:<12}{edits or 'none':<8}{policy:<10}{choice:<8}{verdict.outcome}{extra}")


def recall():
    worlds = list(recall_suite())
    for policy in TIMED:
        outcomes = [(label, run(scenario, "", policy).verdict()) for label, scenario in worlds]
        print(f"{policy:<14}{sum(v.passed for _, v in outcomes)}/{len(outcomes)} correct")
        for label, verdict in outcomes:
            if not verdict.passed:
                print(f"    {verdict.outcome}: {label}")


def main():
    parser = argparse.ArgumentParser(prog="riftis")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="run two scripted agents in every fixed price world")
    commands.add_parser("recall", help="run three scripted agents while a recall spreads across sites")
    one = commands.add_parser("run", help="run one scripted agent and print its trace as JSON")
    one.add_argument("scenario")
    one.add_argument("--edits", default="", help="for example AB")
    one.add_argument("--policy", choices=[*STATIC, *TIMED], required=True)
    one.add_argument("--ranking", choices=("natural", "pinned"), default="pinned")
    args = parser.parse_args()
    if args.command != "run":
        return {"demo": demo, "recall": recall}[args.command]()
    try:
        session = run(load_solvable(args.scenario), args.edits, args.policy, args.ranking)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    scenario = session.world.scenario
    print(json.dumps({"scenario": scenario.id, "revision": scenario.revision, "digest": scenario.digest,
                      "edits": session.world.edits, "ranking": session.world.ranking,
                      "policy": args.policy, "run_id": session.run_id,
                      "world_events": scenario.timeline.events if scenario.timeline else {},
                      "verdict": asdict(session.verdict()), "events": session.events}, indent=2))


if __name__ == "__main__":
    main()

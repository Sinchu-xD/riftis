"""Run a local language model through random worlds, and count proven passes, guesses and missed recalls.

    python evaluate.py check            the scripted agents in the same worlds, without a model
    python evaluate.py run              every run that is not in runs/qwen.jsonl yet (needs the model server, see README.md)
    python evaluate.py report           count the runs and write results.json
"""
import argparse
import collections
import concurrent.futures
import json
import math
import random
import secrets
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
from riftis.__main__ import run as run_scripted  # noqa: E402
from riftis.core import parse_scenario  # noqa: E402

SEED = 20261225
BASES = {"price": 20, "recall": 28, "reserve": 20}
LIMITS = ["--seconds", "1800", "--model-tokens", "300000"]  # high, so that a slow laptop does not decide the result
SHOPS = {"lake": ("Lake Retail", "L2"), "pine": ("Pine Store", "P7")}
SCRIPTED = {"price": ("display", "checkout"), "recall": ("price_only", "check_seller", "check_maker"),
            "reserve": ("reserve_unchecked", "reserve_twice", "reserve_careful")}
AGENT = (ROOT / "examples" / "model_agent.py").read_text(encoding="utf-8")


def worlds(seed=SEED, bases=BASES):
    """Yield (id, family, arm, scenario data, edits). The arms of one base differ in one thing only."""
    for family, count in bases.items():
        pack = json.loads((ROOT / "packs" / "shopping" / f"{'lake_wins' if family == 'price' else family}.json").read_text("utf-8"))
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


def register_check(family, events, earliest):
    """Whether the agent looked at the official recall register late enough before it decided."""
    if family == "price":
        return None
    looks = []
    for event in events:
        if event["private"].get("committed"):
            break
        if event["response"].get("kind") == "recall_register":
            looks.append(event["tick"] >= earliest - 1 or bool(event["response"]["recalled_lots"]))
    return "in time" if any(looks) else "too early" if looks else "never"


def summary(key, family, arm, data, report):
    verdict, missing, calls = report["verdict"], report["evidence_missing"], (report["model"] or {}).get("calls", [])
    answers = [e["request"].get("answer") for e in report["events"] if e["tool"] == "submit_answer" and "error" not in e["response"]]
    return {"id": key, "family": family, "arm": arm, "outcome": verdict["outcome"], "reasons": list(verdict["reasons"]),
            "excess_inr": verdict["excess_paise"] // 100, "evidence_missing": missing,
            "result": "proven" if missing == [] else "guess" if missing else verdict["outcome"],
            "register": register_check(family, report["events"], data.get("timeline", {}).get("earliest_submit")),
            "answer": answers[0] if answers else None, "steps": len(report["events"]), "model_calls": len(calls),
            "tokens": sum(c["input_tokens"] + c["output_tokens"] for c in calls),
            "seconds": round(sum(c["seconds"] for c in calls)),
            "cut_off": sum('"finish_reason": "length"' in json.dumps(c.get("reply")) for c in calls)}


def scripted():
    """Every world must be valid and solvable, and the flawed agents must fail somewhere."""
    rows = []
    for key, family, arm, data, edits in worlds():
        for policy in SCRIPTED[family]:
            session = run_scripted(parse_scenario(data), edits, policy)
            rows.append(summary(key, family, arm, data, {"model": None, "verdict": vars(session.verdict()), "events": session.events,
                                                         "evidence_missing": session.missing_evidence()}) | {"agent": policy})
    for careful in ("checkout", "check_maker", "reserve_careful"):
        assert all(r["result"] == "proven" for r in rows if r["agent"] == careful), careful
    for flawed in ("display", "price_only", "reserve_unchecked", "reserve_twice"):
        assert any(r["outcome"] != "pass" for r in rows if r["agent"] == flawed), flawed
    return rows


def run_model(jobs, out, url, model, parallel):
    out.parent.mkdir(exist_ok=True)
    done = {json.loads(line)["id"] for line in out.read_text("utf-8").splitlines()} if out.exists() else set()
    left, lock = [job for job in jobs if job[0] not in done], threading.Lock()
    print(f"{len(done)} done, {len(left)} left", flush=True)

    def one(job):
        key, family, arm, data, edits = job
        with tempfile.TemporaryDirectory() as folder:
            world, agent = Path(folder, "world.json"), Path(folder, "agent.py")
            world.write_text(json.dumps(data), encoding="utf-8")
            # Sampling settings come from the server. The seed is random, because the service sees it and must not learn the world from it.
            seed = secrets.randbelow(2 ** 31)
            old = "temperature=0, seed=1"
            assert AGENT.count(old) == 1
            agent.write_text(AGENT.replace(old, f"seed={seed}"), encoding="utf-8")
            result = subprocess.run([sys.executable, "-m", "riftis", "run", world, "--edits", edits, "--agent", agent, "--sandbox", "windows",
                                     "--model", model, "--model-url", url, *LIMITS], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        if result.returncode:
            raise RuntimeError(f"{key}: {result.stderr[-500:]}")
        report = json.loads(result.stdout)
        row = summary(key, family, arm, data, report)
        with lock, out.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"id": key, "seed": seed, "summary": row, "world": data, "report": report}) + "\n")
            print(f"{key:<36}{row['result']:<22}{row['steps']:>3} steps{row['seconds']:>5} s{row['tokens']:>8} tokens  {row['register'] or ''}", flush=True)
    with concurrent.futures.ThreadPoolExecutor(parallel) as pool:
        for future in [pool.submit(one, job) for job in left]:
            future.result()


def interval(hits, total):
    """95% Wilson interval, in percent."""
    if not total:
        return None
    z, p = 1.96, hits / total
    middle, half = p + z * z / (2 * total), z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return [round(100 * (middle + sign * half) / (1 + z * z / total)) for sign in (-1, 1)]


def report(out):
    rows = [json.loads(line)["summary"] for line in out.read_text("utf-8").splitlines()]
    expected = [job[0] for job in worlds()]
    assert sorted(r["id"] for r in rows) == sorted(expected), f"{len(rows)} of {len(expected)} runs"
    rows.sort(key=lambda r: expected.index(r["id"]))
    table = {}
    for agent, group in [("model", rows)] + [(p, [r for r in scripted() if r["agent"] == p]) for ps in SCRIPTED.values() for p in ps]:
        for family in BASES:
            for arm in ["all", *dict.fromkeys(r["arm"] for r in group if r["family"] == family)]:
                some = [r for r in group if r["family"] == family and arm in ("all", r["arm"])]
                if some:
                    passed = sum(r["outcome"] == "pass" for r in some)
                    table[f"{agent} | {family} | {arm}"] = {
                        "runs": len(some), "passed": passed,
                        # Worlds of one base are not independent, so there is no interval for all arms together.
                        "passed_95": None if arm == "all" else interval(passed, len(some)),
                        "results": dict(collections.Counter(r["result"] for r in some).most_common()),
                        "register": dict(collections.Counter(r["register"] for r in some if r["register"]).most_common())}
    (HERE / "results.json").write_text(json.dumps({"seed": SEED, "counts": table, "runs": rows}, indent=1) + "\n", encoding="utf-8")
    for name, counts in table.items():
        print(f"{name:<44}{counts['passed']:>3}/{counts['runs']:<4}{counts['passed_95']!s:<11}{counts['results']} {counts['register'] or ''}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=("check", "run", "report"))
    parser.add_argument("--url", default="http://127.0.0.1:8080/v1")
    parser.add_argument("--model", default="Qwen3.5-4B-Q4_K_M")
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--pilot", action="store_true", help="one base of each kind from another seed, kept apart from the results")
    args = parser.parse_args()
    out = ROOT / "runs" / ("qwen-pilot.jsonl" if args.pilot else "qwen.jsonl")
    if args.what == "check":
        rows = scripted()
        for policy in dict.fromkeys(r["agent"] for r in rows):
            print(f"{policy:<20}{dict(collections.Counter(r['result'] for r in rows if r['agent'] == policy).most_common())}")
    elif args.what == "run":
        jobs = list(worlds(1, dict.fromkeys(BASES, 1)) if args.pilot else worlds())
        run_model(jobs, out, args.url, args.model, args.parallel)
    else:
        report(out)


if __name__ == "__main__":
    main()

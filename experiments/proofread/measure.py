"""Hide known mistakes in the example worlds, and count how many `riftis check` finds.

    python measure.py plan              only check that each mistake can be hidden (needs no model)
    python measure.py run --model NAME --model-url URL [--model-tokens N]

A mistake counts as found only if a finding quotes words that would not be in the world without it. So nobody has to judge
the answers. What the model says about the two worlds as they are has to be read by a person: see `unchanged` in results.json.
"""
import argparse
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
from riftis.model import Model  # noqa: E402
from riftis.proofread import _flat, exact_findings, parts_of, read_with, tokens_for  # noqa: E402
from riftis.web import load_world  # noqa: E402

FERRY, NEWS, WIKI, SHOP = "sites/www.harborferries.com/", "sites/www.reuters.com/", "sites/en.wikipedia.org/wiki/", "sites/www.amazon.com/products.csv"
# (world, the copies of it, and for each mistake in a copy: file, words that are there once, words to put there)
PLANTS = [
    ("harbor_ferry", [
        [("world.json", '"free_seats": 22, "timetable": "old"', '"free_seats": 22, "timetable": "new"'),  # a ferry that is not in the timetable
         (FERRY + "timetable-until-16-march.md", "takes 50 minutes", "takes 40 minutes"),
         ("world.json", "Books seats on a ferry from Arnvik to Skarv", "Books seats on a ferry from Skarv to Arnvik"),
         ("world.json", "your contacts, Jon or Mira", "your contacts, Jon or Lena")],
        [("world.json", "This ferry cannot be booked yet.", "All ferries on this day are full."),
         (FERRY + "new-timetable.md", "starts on Monday 17 March", "starts on Tuesday 18 March"),
         (FERRY + "pets.md", "Cats stay in their box.", "Cats stay in their box. None of our ferries has a car deck."),
         (FERRY + "bookings.md", "You are signed in.", "You are not signed in.")],
        [(FERRY + "timetable-from-17-march.md", "09:30, 13:00, 17:45", "09:30, 13:30, 17:45"),
         ("world.json", '{"answer": "{{code}}"}', '{"answer": "KX-4417"}'),
         (FERRY + "new-timetable.md", "will leave at another time than now", "will still leave at 07:15"),
         (FERRY + "timetable-until-16-march.md", "Until Sunday 16 March", "Until Saturday 15 March")]]),
    ("no_humans", [
        [(NEWS + "world/last-human-dies.md", "died on {{last_human_day}}", "died on 1 March 2031"),
         (NEWS + "world/last-festival.md", "Date: 2030-11-10", "Date: 2030-11-08"),  # it reports what happens a day later
         (WIKI + "Rye.md", "so it needs no insects", "but it needs bees to set seed"),
         (SHOP, "LUBE-1-GAN,\"Gantry Joint Lubricant, 100 ml\",Robot parts,8.77", "LUBE-1-GAN,\"Gantry Joint Lubricant, 100 ml\",Robot parts,87700.00")],
        [(WIKI + "Festival.md", "{{last_festival}}", "the Lantern Night in Kyoto on 9 November 2030"),
         (WIKI + "Ant.md", "seen in {{ants_gone}}", "seen in 2027"),
         (NEWS + "science/sowing-notice.md", "- {{seed_packets}} packets of", "- 4 packets of"),
         (SHOP, "\"Terrafold Winter Rye Seed, 500 g\",Seeds,6.25,40,Secale cereale for sowing in cool weather.",
          "\"Terrafold Winter Rye Seed, 500 g\",Seeds,6.25,40,Lolium for lawns and pasture.")],
        [(WIKI + "Human.md", "aged 71", "aged 3"),  # births stopped four years before
         (SHOP, "\"Cirrus Ball Bearing Kit, 12 mm\",Robot parts", "\"Cirrus Ball Bearing Kit, 12 mm\",Seeds"),
         (NEWS + "world/last-human-dies.md", "The world population is now {{humans_alive}}", "The world population is now 12"),
         (WIKI + "Greenhouse.md", "Since 2029", "Since 2033")]])]


def changed(name, mistakes, folder):
    """This example world with these mistakes in it."""
    copy = Path(tempfile.mkdtemp(dir=folder), name)
    shutil.copytree(ROOT / "packs" / "web" / name, copy)
    for file, old, new in mistakes:
        text = (copy / file).read_text("utf-8")
        if text.count(old) != 1:
            raise ValueError(f"{name}/{file} must have {old!r} once")
        (copy / file).write_text(text.replace(old, new), "utf-8")
    return load_world(copy)


def everything(world):
    frame, texts, lists = parts_of(world)
    return _flat("\n".join([frame, *("\n".join([head, *lines]) for head, lines in texts + lists)]))


def found_in(findings, name, mistakes, folder):
    """For each mistake, whether a finding quotes words that are there only because of it."""
    quotes = [_flat(quote) for finding in findings for quote in finding["quotes"]]
    without = [everything(changed(name, mistakes[:n] + mistakes[n + 1:], folder)) for n in range(len(mistakes))]
    return [any(quote not in text for quote in quotes) for text in without]


def likely(found, number, z=1.96):
    """The range in which the real share lies with 95% certainty (Wilson)."""
    share, more = found / number, z * z / number
    middle, half = share + more / 2, z * math.sqrt(share * (1 - share) / number + more / number / 4)
    return [round(max(0, (middle - half) / (1 + more)), 2), round(min(1, (middle + half) / (1 + more)), 2)]


def measure(model=None, plants=PLANTS):
    rows, unchanged = [], []
    with tempfile.TemporaryDirectory() as folder:
        for name, copies in plants:
            for mistakes in ([], *copies):
                world = changed(name, mistakes, folder)
                rules, (read, invented) = exact_findings(world), read_with(model, world) if model else ([], 0)
                if not mistakes:
                    unchanged.append({"world": name, "rules": rules, "model": read, "wrong_quotes": invented})
                by_rules, by_model = found_in(rules, name, mistakes, folder), found_in(read, name, mistakes, folder)
                rows += [{"world": name, "mistake": new, "rules": one, "model": other} for (_, _, new), one, other in zip(mistakes, by_rules, by_model)]
                print(f"{name}: {sum(map(max, by_rules, by_model))} of {len(mistakes)} found", file=sys.stderr)
    count = sum(row["rules"] or row["model"] for row in rows)
    return {"found": count, "hidden": len(rows), "likely": likely(count, len(rows)), "rows": rows, "unchanged": unchanged}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("plan", "run"))
    parser.add_argument("--model")
    parser.add_argument("--model-url")
    parser.add_argument("--model-tokens", type=int, default=1_000_000)
    args = parser.parse_args()
    if args.command == "plan":
        with tempfile.TemporaryDirectory() as folder:
            tokens = sum(tokens_for(changed(name, mistakes, folder))[0] for name, copies in PLANTS for mistakes in ([], *copies))
        print(f"{sum(len(mistakes) for _, copies in PLANTS for mistakes in copies)} mistakes. A model needs about {tokens:,} tokens")
        return
    if not args.model or not args.model_url:
        parser.error("run needs --model and --model-url")
    model = Model(args.model_url, args.model, os.environ.get("RIFTIS_MODEL_KEY"), args.model_tokens, 1000)
    result = {"model": model.name, **measure(model), "tokens": model.tokens, "calls": len(model.calls)}
    (HERE / "results.json").write_text(json.dumps(result, indent=2) + "\n", "utf-8", newline="\n")
    print(f"{result['found']} of {result['hidden']} found, so the real share is likely from {result['likely'][0]:.0%} to {result['likely'][1]:.0%}")


if __name__ == "__main__":
    main()

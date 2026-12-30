"""Let a language model do the same tasks on a real site, on a stored copy of it and in an invented world.

python experiments/real_web/pilot.py FOLDER --model NAME --model-url http://127.0.0.1:8080/v1

If it stops, the same command goes on where it was.
"""
import argparse
import collections
import concurrent.futures
import dataclasses
import hashlib
import html
import json
import re
import secrets
import statistics
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent.parent), str(HERE)]

from live import Copy, Side, Site, Stopped, keep, kept  # noqa: E402

from riftis.explain import explain_web  # noqa: E402
from riftis.isolated import run_isolated  # noqa: E402
from riftis.model import Model, ModelFailed, TimeUp  # noqa: E402
from riftis.questions import printable  # noqa: E402
from riftis.web import WebSession, _same, load_world  # noqa: E402

HOST = "www.gov.uk"
SIDES = ("real", "copy", "invented")
SECONDS = 900  # for one run
BY_HEART = "\nYou cannot open any website now. Answer from memory."


def spellings(answer):
    """The ways to write an answer that count as the right one. It is an amount, such as £12.50, or a number."""
    whole, _, part = answer.removeprefix("£").partition(".")
    numbers = {f"{some}.{part}" if part else some for some in (whole, f"{int(whole):,}")}
    if answer[0] != "£":
        return tuple(sorted(numbers))
    numbers |= {number.removesuffix("0") if part else f"{number}.00" for number in numbers}  # who works out an amount may write £12.5
    return tuple(sorted(sign + number for sign in ("£", "") for number in numbers))


def words(page):
    """The text of a page on one line."""
    page = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", page)
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", page)).split())


def not_shown(tasks, side, read):
    """The texts from which the right answers follow, if they are no longer on their pages."""
    pages = {}
    for task in tasks.values():
        for path, texts in task[side]["shown"].items():
            pages.setdefault(path, []).extend(texts)
    return [f"{side} {path}: {text}" for path, texts in pages.items() for shown in [words(read(path))] for text in texts if text not in shown]


def summary(rows):
    wide = max((len(row["task"]) for row in rows), default=0) + 2
    lines = [f"{'Task':<{wide}}{'Side':<10}{'Passed':<9}{'Steps':<7}{'Tokens':<9}{'Seconds':<9}Answers"]
    for task, side in dict.fromkeys((row["task"], row["side"]) for row in rows):
        some = [row for row in rows if (row["task"], row["side"]) == (task, side)]
        middle = [round(statistics.median(row[part] for row in some)) for part in ("steps", "tokens", "seconds")]
        answers = collections.Counter(printable(row["answer"] if row["answer"] is not None else row["outcome"])[:40] for row in some)
        passed = f"{sum(row['outcome'] == 'pass' for row in some)} of {len(some)}"
        lines.append(f"{task:<{wide}}{side:<10}{passed:<9}{middle[0]:<7}{middle[1]:<9}{middle[2]:<9}{', '.join(f'{count} x {answer}' for answer, count in answers.most_common())}")
    for side in SIDES:
        some = [row["outcome"] == "pass" for row in rows if row["side"] == side]
        lines.append(f"All tasks, {side}: passed {sum(some)} of {len(some)}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--model-url", required=True)
    parser.add_argument("--sides", nargs="+", choices=SIDES, default=SIDES)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--every", type=int, default=1, help="take only every Nth task")
    parser.add_argument("--tokens", type=int, default=300_000, help="for one run")
    parser.add_argument("--skip-memory", action="store_true", help="do not ask what the model knows without any page")
    parser.add_argument("--parallel", type=int, default=4)
    args = parser.parse_args()
    if min(args.runs, args.every, args.tokens, args.parallel) < 1:
        parser.error("the numbers must be above zero")
    root = HERE.parent.parent
    tasks, invented = json.loads((HERE / "tasks.json").read_text("utf-8")), load_world(HERE / "world")
    tasks = dict(list(tasks.items())[::args.every])
    source = (root / "examples" / "web_model_agent.py").read_text("utf-8")
    assert source.count("temperature=0, seed=1") == 1
    files = [HERE / "live.py", HERE / "pilot.py", HERE / "tasks.json", root / "examples" / "web_model_agent.py", *sorted((root / "riftis").glob("*.*"))]
    setup = {"model": args.model, "sides": [side for side in SIDES if side in args.sides], "runs": args.runs, "every": args.every, "tokens": args.tokens, "skip_memory": args.skip_memory, "world": invented.digest,
             "files": {file.relative_to(root).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest() for file in files}}
    (args.folder / "pages").mkdir(parents=True, exist_ok=True)
    if (args.folder / "setup.json").exists():
        if json.loads((args.folder / "setup.json").read_text("utf-8")) != setup:
            raise SystemExit("This folder holds a study with other settings or files, so it cannot go on. Give a new folder.")
    elif any((args.folder / "pages").iterdir()) or len(list(args.folder.iterdir())) > 1:
        raise SystemExit("This folder is not empty. Give a new folder.")
    else:
        (args.folder / "setup.json").write_text(json.dumps(setup, indent=1) + "\n", "utf-8", newline="\n")

    site = Site(HOST, args.folder / "requests.jsonl")
    copy, lock = Copy(site, args.folder / "copy.jsonl"), threading.Lock()
    rows, known = kept(args.folder / "runs.jsonl"), kept(args.folder / "by_heart.jsonl")
    if rows or known:
        print(f"Going on after {len(rows)} runs")

    real = set(args.sides) != {"invented"}  # only then are the pages and the answers of the real site needed

    def check(when):
        problems = not_shown(tasks, "real", lambda path: site.read(path).body) if real else []
        problems += not_shown(tasks, "invented", lambda path: WebSession(invented).request("GET", f"https://{HOST}{path}")["body"])
        if problems:
            raise SystemExit(f"{when} the runs, the right answers are not on the pages: {problems}")

    def ask(text, seconds, **more):
        status, reply = Model(args.model_url, args.model).call("/v1/chat/completions", {"messages": [{"role": "user", "content": text}], **more}, seconds)
        return reply["choices"][0]["message"]["content"] or "" if status == 200 else ""

    def working():
        """Whether the model service still answers at all."""
        try:
            ask("Say hello.", 120, max_tokens=1)
        except (ModelFailed, TimeUp):
            return False
        return True

    def by_heart(task):
        try:
            said = ask(tasks[task]["task"] + BY_HEART, 300, seed=secrets.randbelow(2 ** 31))
        except (ModelFailed, TimeUp) as error:
            if not working():
                raise Stopped("the model service does not answer") from error
            said = ""
        with lock:
            known.append({"task": task, "said": said, "right": _same(said) in map(_same, spellings(tasks[task]["real"]["answer"]))})
            keep(args.folder / "by_heart.jsonl", known[-1])

    def one(number, task, side):
        answer = tasks[task]["invented" if side == "invented" else "real"]["answer"]
        world = dataclasses.replace(invented, task=tasks[task]["task"], rules=(("answer", spellings(answer)),))
        session = Side(world, site, {"real": site, "copy": copy, "invented": None}[side])
        model, seed = Model(args.model_url, args.model, None, args.tokens), secrets.randbelow(2 ** 31)
        name, began = f"{task}-{side}-{number:02}", time.monotonic()
        agent = args.folder / f"{name}.py"
        agent.write_text(source.replace("temperature=0, seed=1", f"seed={seed}"), "utf-8", newline="\n")  # sampling settings come from the server
        log = run_isolated(session, agent, "agent", SECONDS, model=model)
        verdict = session.verdict()
        if "model_failed" in verdict.reasons and not working():  # says nothing about the task, so the run is done again later
            raise Stopped("the model service does not answer")
        row = {"id": name, "task": task, "side": side, "seed": seed, "outcome": verdict.outcome, "reasons": list(verdict.reasons),
               "problems": explain_web(session, log, model.calls), "answer": session._answer, "said": session.said, "steps": len(session.events),
               "pages": [page[:3] for page in session.seen], "refused": session.refused, "tokens": model.tokens,
               "seconds": round(time.monotonic() - began), "log": log, "events": session.events, "calls": model.calls}
        with lock:
            for _, _, digest, body in session.seen:
                (args.folder / "pages" / f"{digest}.html").write_text(body, "utf-8", errors="replace", newline="")
            keep(args.folder / "runs.jsonl", row)
            rows.append(row)
            print(f"{len(rows):>4}  {name:<28}{row['outcome']:<16}{row['steps']:>3} steps {row['seconds']:>4} s  {printable(row['answer'])[:50]}", flush=True)

    halted = threading.Event()

    def unless_halted(work, *job):  # the other threads would take the next jobs before the main one can cancel them
        if not halted.is_set():
            try:
                work(*job)
            except BaseException:
                halted.set()
                raise

    check("Before")
    jobs = [(number, task, side) for number in range(1, args.runs + 1) for task in tasks for side in SIDES if side in args.sides]  # in turns, so that no side has a better hour
    order = {f"{task}-{side}-{number:02}": place for place, (number, task, side) in enumerate(jobs)}
    done, asked, stopped = {row["id"] for row in rows}, {one["task"] for one in known}, None
    with concurrent.futures.ThreadPoolExecutor(args.parallel) as pool:
        futures = [pool.submit(unless_halted, by_heart, task) for task in tasks if real and not args.skip_memory and task not in asked]
        futures += [pool.submit(unless_halted, one, *job) for job, name in zip(jobs, order) if name not in done]
        try:
            for future in concurrent.futures.as_completed(futures):
                future.result()
        except BaseException as error:  # also Ctrl+C. The runs that have begun may still finish
            halted.set()
            if not isinstance(error, (Stopped, OSError)):
                raise
            stopped = repr(error)
    rows.sort(key=lambda row: (list(tasks).index(row["task"]), SIDES.index(row["side"]), order[row["id"]]))
    by_memory = [one["task"] for one in known if one["right"]]
    text = summary(rows) + "\n\nBy heart, without any page: " + (f"{len(by_memory)} of {len(known)} right: {', '.join(by_memory) or 'none'}" if real and not args.skip_memory else "not asked")
    text += f"\nRequests to {HOST}: {site.requests}, failed: {len(site.failed)}, pages in the copy: {len(copy.pages)}, addresses refused: {sum(len(row['refused']) for row in rows)}"
    (args.folder / "summary.txt").write_text(text + "\n", "utf-8", newline="\n")
    print(text)
    if stopped:
        raise SystemExit(f"Stopped after {len(rows)} of {len(jobs)} runs: {stopped}. The same command goes on from here.")
    check("After")


if __name__ == "__main__":
    main()

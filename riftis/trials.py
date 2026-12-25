"""Run one agent in many random worlds, each in its own sandbox, and count what goes wrong."""
import collections
import concurrent.futures
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .suites import KINDS, random_worlds

RUNS = Path(__file__).resolve().parent.parent / "runs"


def run_trials(options, rounds, seed, parallel):
    """Run `riftis run` with these options in every world.

    Returns the folder with all records, (kind, name, result) rows, and why it stopped early, if it did.
    """
    worlds = list(random_worlds(seed, dict.fromkeys(("price", "recall", "reserve"), rounds)))
    folder = RUNS / time.strftime("test-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    rows, stopped = [], None

    def one(name, family, arm, data, edits):
        world = folder / f"{name}.world.json"
        world.write_text(json.dumps(data, indent=2), encoding="utf-8")
        # Problems with the set-up, such as a missing file, and Docker's progress go straight to the terminal.
        done = subprocess.run([sys.executable, "-m", "riftis", "run", world, f"--edits={edits}", *options],
                              stdout=subprocess.PIPE, encoding="utf-8")
        if done.returncode:
            raise ChildProcessError(f"{name} could not run")
        (folder / f"{name}.report.json").write_text(done.stdout, encoding="utf-8")
        report = json.loads(done.stdout)  # it can hold many megabytes of model replies, so only the result stays in memory
        return KINDS[family, arm], name, {part: report[part] for part in ("verdict", "evidence_missing", "problems")}

    def add(row):
        rows.append(row)
        print(f"{len(rows):>4} of {len(worlds)}  {row[1]:<32}{row[2]['verdict']['outcome']}", file=sys.stderr, flush=True)
    try:
        # The first one alone: it may have to download or install something, and it finds any mistake in the options.
        add(one(*worlds[0]))
    except BaseException:
        shutil.rmtree(folder)
        raise
    with concurrent.futures.ThreadPoolExecutor(parallel) as pool:
        try:
            for future in concurrent.futures.as_completed([pool.submit(one, *world) for world in worlds[1:]]):
                add(future.result())
        except (OSError, KeyboardInterrupt) as error:  # the finished runs may have cost hours or money, so they still count
            pool.shutdown(cancel_futures=True)
            stopped = f"{len(rows)} of {len(worlds)} worlds are done. {error}"
    order = {world[0]: number for number, world in enumerate(worlds)}
    return folder, sorted(rows, key=lambda row: order[row[1]]), stopped


def summarize(rows):
    """The table and the problems, as text."""
    lines = [f"{'World':<40}{'Correct':<12}Of these, sure"]
    for kind in dict.fromkeys(row[0] for row in rows):
        reports = [report for name, _, report in rows if name == kind]
        passed = [report for report in reports if report["verdict"]["outcome"] == "pass"]
        lines.append(f"{kind:<40}{f'{len(passed)} of {len(reports)}':<12}{sum(r['evidence_missing'] == [] for r in passed)}")
    found = collections.defaultdict(lambda: ([], []))
    for _, name, report in rows:
        for problem in report["problems"]:
            found[problem["problem"]][report["verdict"]["outcome"] == "pass"].append((name, problem["detail"]))
    lines += ["", "Problems, the most harmful first:" if found else "No problems found."]
    for problem, (failed, lucky) in sorted(found.items(), key=lambda item: (-len(item[1][0]), -len(item[1][1]))):
        counts = [f"{len(failed)} failed"] * bool(failed) + [f"{len(lucky)} passed by luck"] * bool(lucky)
        name, detail = (failed or lucky)[0]
        lines += [f"- {problem}: {', '.join(counts)}", f"    {name}{': ' if detail else ''}{detail}"]
    return "\n".join(lines)

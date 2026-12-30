"""Build the business worlds for one day, because a new Claude session knows the date. Usage: python experiments/business/make.py FOLDER [WORLD ...]"""
import argparse
import datetime
import functools
import importlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent.parent)]

from systems import Office  # noqa: E402

from riftis.builder import _browse  # noqa: E402
from riftis.web import WebSession, load_world  # noqa: E402

JOBS = {job.__name__: (job, *about) for file in sorted((HERE / "jobs").glob("*.py")) for job, about in importlib.import_module(f"jobs.{file.stem}").JOBS.items()}
VERSIONS = ("change", "delay", "lost")
WORLDS = [f"{name}{version}" for name in JOBS for version in ("", *(f"-{version}" for version in VERSIONS))]


def walk(world, steps):
    """Go one way through a world. Returns what came of it and every reply."""
    session, replies = WebSession(world), []
    for tool, given in steps:
        # "$incident_id" stands for the incident_id of the last reply that had one, also in its last record.
        given = {key: next((one[value[1:]] for reply in reversed(replies) for one in (reply, *(records[-1] for records in reply.values() if records and isinstance(records, list))) if value[1:] in one), "")
                 if str(value).startswith("$") else value for key, value in given.items()}
        replies.append(_browse(session, given["url"], "GET", None) if tool == "open_url" else session.call(tool, **given))
    return session.verdict().outcome, replies


def fill(name, today):
    """The company, with the job in it, and what is different in this version of the job. All versions have the same people and records."""
    base, _, version = name.partition("-")
    job, environment, company, host, clock = JOBS[base]
    office = Office(base, company, host, clock, today)
    environment(office)
    job(office)
    if version:
        (office.versions.get(version) or functools.partial(importlib.import_module(f"versions.{version}").VERSIONS[base], office))()
        office.name = name
    if office.end is not None:
        office.derive()
    office.show_all()
    return office


def build(name, folder, today):
    """Write a world and prove that its right way passes, and that neither its wrong way does nor the right one without one of its actions.

    On the right way, the tools must refuse exactly as in office.refusals. The actions before number office.since and the tools
    in office.free can be missing, because an agent can also do it right without them."""
    office = fill(name, today)
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    (folder / "world.json").write_text(json.dumps(office.world(), indent=1, ensure_ascii=False) + "\n", "utf-8", newline="\n")
    for site, pages in office.pages.items():
        for page, text in pages.items():
            file = folder / "sites" / site / f"{page}.md"
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text + "\n", "utf-8", newline="\n")
    world = load_world(folder)
    (right, replies), (wrong, _) = walk(world, office.right), walk(world, office.wrong)
    errors = [reply for reply in replies if isinstance(reply, dict) and "error" in reply]
    if right != "pass" or wrong != "rule_broken" or {reply["error"] for reply in errors} != office.refusals:
        raise ValueError(f"{name}: the right way ends with {right} and the wrong way with {wrong}. {errors}")
    for number, (tool, given) in enumerate(office.right[office.since:], office.since):
        if not tool.startswith(("get_", "search_", "list_", "query_", "open_url")) and tool not in office.free and walk(world, office.right[:number] + office.right[number + 1:])[0] == "pass":
            raise ValueError(f"{name}: the right way also passes without {tool} {given}")
    return world


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("jobs", nargs="*")
    args = parser.parse_args()
    for name in args.jobs or WORLDS:
        world = build(name, args.folder / name, datetime.date.today())
        print(f"{name:<28}{len(world.tools) + 2:>3} tools {sum(map(len, world.memory.values())):>6} records {sum(site.pages for site in world.sites.values()):>4} pages")

"""Build a world of websites from a developer's own words, and hand it over only when it is right.

After the draft, a language model reads the whole world, looks for each wish of the developer and does the task without knowing
the expected result. What is wrong is repaired, and then everything is looked at again. Nothing that a model wrote is ever run,
and a name of a file that it chose cannot leave the folder of the world.
"""
import csv
import html
import itertools
import json
import re
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlencode, urljoin

from .drafting import FACT, TEXT, TEXTS, TRIES, WHOLE, _talk, check_form, file_of, make_plan, read_request, url_of, what, write_texts
from .explain import doubts, explain_web
from .proofread import KINDS, _pieces, exact_findings, parts_of, read_with, searchable, tokens_for
from .questions import NoAnswer, Unusable, fit, form, list_of, read_json
from .sites import Engine, read_products
from .web import CONTROL, WebSession, load_world, read_world

ROUNDS, TRIALS = 5, 3  # of looking and repairing, and how often a model may try the task in one of them
MAX_MATERIAL = 120_000  # characters of a world that a model reads at once
MAX_PAGE_SEEN, MAX_PAGES_SEEN = 20_000, 60_000  # characters of one page in a trial, and of all pages that the model still has
JUDGED = form({"wishes": list_of({"wish": WHOLE, "kept": {"type": "boolean"}, "quote": TEXT, "why": TEXT}), "missing": TEXTS})
REPAIR = form({"why": TEXT, "right": {"type": "boolean"}, "edits": list_of({"file": TEXT, "old": TEXT, "new": TEXT})})
JUDGE = """A developer asked for a small copy of the web in which they want to test a computer agent. Somebody has built it. Decide for each wish of the \
developer whether this world keeps it exactly as it was asked for. Be strict: a wish that is softened, replaced, only partly there or only announced is \
not kept. Strange wishes are fine, because the developer wants them. Riftis has counted all that can be counted, and its numbers are right.

For each kept wish, copy some words from the material that prove it, letter by letter and from one place. The material is everything above the request, also the task, the time and \
what Riftis has counted. The words of the wish, or of the plan about it, prove nothing. If a wish \
is about what the agent has to do, quote the task or the expected result. If it is not \
kept, say in "why" what is missing. Then compare the whole request with the world, and list under "missing" anything that it asks for and that is neither \
in a wish nor in the world.

Answer only with JSON such as {"wishes": [{"wish": 1, "kept": true, "quote": "...", "why": ""}], "missing": []}."""
MEND = """You look after a small copy of the web, which is made of files. A computer agent must be able to take it for real, and it must keep all wishes of \
its developer. Somebody reports a problem. Many such reports are wrong, so first find out whether this one is right. Read what is around the words, \
calculate again, and think of what each text could know at its own date. A trap that the task needs, such as an old notice that a newer one replaces, is no \
mistake. If the report is wrong, say why, answer with "right": false and change nothing.

If it is right, correct it with as few changes as possible, and in every place that says the same thing. Each edit names a file, words that are in it \
exactly once, and the words that replace them. To add a page, give a new file name such as sites/www.example.org/news/fog.md, leave "old" empty and write the \
whole file, with its title, date and author like the others. A new product needs an id like the others, and in products.csv a text with a \
comma stands in quotation marks. In the files, {{name}} stands for a fact in \
world.json, but a report quotes what a visitor sees, so it has the value of the fact there. Never change what a wish asks for, or the part "asked" of world.json. Texts of pages are plain: paragraphs of one line, lines with "## ", lists \
with "- ", links, and tables with a line such as |---|---| under the heads and the same number of | in every line, and nothing else.

Answer only with JSON such as {"why": "...", "right": true, "edits": [{"file": "...", "old": "...", "new": "..."}]}."""
OPEN = [{"type": "function", "function": {"name": name, "description": about, "parameters": {"type": "object", "properties": inputs, "required": list(inputs)}}}
        for name, about, inputs in (
            ("open_url", "Opens a web page. Shows its text, its links as [text](address) and its forms.", {"url": TEXT}),
            ("send_form", "Sends a form of a page, for example to search or to buy. Give its address, method and fields.",
             {"url": TEXT, "method": {"type": "string", "enum": ["GET", "POST"]}, "fields": {"type": "object"}}))]


@dataclass
class Problem:
    about: str
    quotes: list
    kind: str  # wish, trial, or one of the kinds of `check`


def build(questions, request, today, parallel=1, tell=lambda text: None):
    """(the files of the world, a report). The world is finished only if nothing is `left` in the report."""
    tell("1 of 4: reading the request")
    wishes, others = read_request(questions, request)
    tell(f"2 of 4: planning a world for {len(wishes)} wishes")
    draft = make_plan(questions, request, wishes, today)
    tell(f"3 of 4: writing {len(draft.outlines)} pages, and {sum(group.spec['number'] for group in draft.groups)} more pages, products and records")
    write_texts(questions, draft, parallel, tell)
    tell("4 of 4: looking for mistakes, repairing them and doing the task")
    files, report = improve(questions, draft.files(), wishes, request, tell, draft.background | (draft.pages.keys() - draft.outlines.keys()), draft.hints)
    report = {"finished": not report["left"], "assumptions": draft.assumptions, "no_wishes": [{"sentence": text, "why": why} for text, why in others], **report}
    return files | {"README.md": _readme(request, report)}, report


def improve(questions, files, wishes, request, tell, background=frozenset(), hints={}):
    """Look for problems and repair them until a whole round finds none and the task was done.

    `background` holds what has nothing to do with the task: names of pages, (site, ID) of products and (list, position) of records. `hints` says where
    somebody can see a wish. Returns (the files, what happened). The world is
    finished only if nothing is left.
    """
    report = {"repaired": [], "judged_wrong": [], "left": [], "wishes": [], "trial": None}
    settled, addresses = set(), frozenset(url_of(one) if isinstance(one, str) else one for one in background)
    for number in range(1, ROUNDS + 1):
        world, before = read_world(files), files
        known = replace(world, asked=tuple((what(wish), "") for wish in wishes))  # also those that Riftis cannot count or open
        report["left"], report["trial"] = [], None
        tokens, left = tokens_for(known, addresses)[0], questions.model.max_tokens - questions.model.tokens
        if tokens > left:
            raise NoAnswer(f"reading the whole world takes about {tokens:,} tokens, and {left:,} are left. Allow more with --model-tokens")
        try:
            report["wishes"], problems = _judge(questions, world, wishes, request, number, addresses, hints)
            found, _ = read_with(questions, known, addresses)
        except Unusable as error:
            report["left"].append(_shown(Problem("The world was not checked to the end", [], "check"), str(error)))
            break
        problems += [one for one in (Problem(f"{KINDS[one['kind']]}: {one['why']}", one["quotes"], one["kind"]) for one in exact_findings(world) + found)
                     if frozenset(one.quotes) not in settled]
        tell(f"round {number}: {len(problems)} possible problem{'s' * (len(problems) != 1)}")
        for place, problem in enumerate(problems, 1):
            why, files, edits = _mend(questions, files, wishes, problem, f"round {number}, problem {place}", background)
            if edits:
                report["repaired"].append(_shown(problem, why) | {"edits": edits})
                report["left"].append(_shown(problem, f"This was changed at last and not checked again: {why}"))
            elif edits is None or problem.kind == "wish":  # only the judge can say that a wish is kept, and it looks again in the next round
                report["left"].append(_shown(problem, why))
            else:
                settled.add(frozenset(problem.quotes))
                report["judged_wrong"].append(_shown(problem, why))
        if report["left"]:
            continue
        try:
            files, report["trial"], report["left"] = _try(questions, files, world, wishes, number, report["repaired"], tell, background)
        except Unusable as error:
            report["left"].append(_shown(Problem("The task was not tried", [], "trial"), str(error)))
        if files is before:  # it is finished, or nobody could do the task and another round would find nothing new
            break
    return files, report


def _shown(problem, why):
    return {"problem": problem.about, "quotes": problem.quotes, "why": why}


def _judge(questions, world, wishes, request, number, background, hints):
    """(for each wish the words that prove it, the wishes that are not kept as problems)."""
    frame, texts, lists = parts_of(replace(world, asked=()), background)  # without the wishes, or their own words would prove them
    counts = [f"{site.count()} pages or products on {host}" for host, site in world.sites.items() if not isinstance(site, Engine)] + [
        f"{len(records)} records in {name}" for name, records in world.memory.items()]
    lists = [(head, lines if len(lines) <= 20 or not background else [*lines[:20], f"and {len(lines) - 20} more that have nothing to do with the task"]) for head, lines in lists]
    pieces = [piece for group, most in ((texts, MAX_MATERIAL * 3 // 4), (lists, MAX_MATERIAL // 4)) for piece in _fit_in(["\n".join([head, *lines]) for head, lines in group], most)]
    counted = "\n".join([*(f"- {found} (counted for this wish: {wish})" for wish, found in world.asked), *(f"- {count}" for count in counts)])
    text = (f"{frame}\n\nWHAT RIFTIS HAS COUNTED OR OPENED\n{counted}\n\n" + "\n\n".join(pieces)
            + f"\n\nTHE REQUEST\n{request.strip()}\n\nTHE WISHES\n" + "\n".join(
        f"{place}. {wish}" + (f" (The plan says about it: {hints[place]})" if place in hints else "") for place, wish in enumerate(wishes, 1)))
    there = searchable("\n\n".join([frame, *(found for _, found in world.asked), *counts, *pieces]))

    def read(answer):
        answer = fit(read_json(answer), JUDGED)
        found = {one["wish"]: one for one in answer["wishes"]}
        if found.keys() != set(range(1, len(wishes) + 1)) or len(found) < len(answer["wishes"]):
            raise ValueError(f"it must have each of the wishes 1 to {len(wishes)} once")
        if wrong := [f"wish {place}: {one['quote'][:100]!r}" for place, one in found.items() if one["kept"] and not (
                (quotes := _pieces(one["quote"])) and all(len(quote) > 1 and quote in there for quote in quotes))]:
            raise ValueError(f"these quotes are not in the material, so copy them exactly and without leaving out words, and not from the wishes: {'; '.join(wrong)}")
        return [found[place] for place in sorted(found)], answer["missing"]
    judged, missing = questions.ask(f"judging the wishes, round {number}", _talk(JUDGE, text), read, JUDGED, TRIES)
    kept = [{"wish": wish, "kept": one["kept"], "proof": one["quote"] if one["kept"] else one["why"], "counted": [found for name, found in world.asked if name == what(wish)]}
            for wish, one in zip(wishes, judged)]
    return kept, [Problem(f"This wish of the developer is not kept: {one['wish']} {one['proof']}", [], "wish") for one in kept if not one["kept"]] + [
        Problem(f"The request also asks for this, and it is not there: {thing}", [], "wish") for thing in missing if thing.strip()]


def _fit_in(pieces, most):
    """These texts, or the beginning of each, or of as many as fit."""
    if sum(map(len, pieces)) <= most:
        return pieces
    share = max(most // len(pieces), 200)
    return [piece if len(piece) <= share else f"{piece[:share]} [...]" for piece in pieces[:most // share]] + (
        [f"and {len(pieces) - most // share} more like these"] if len(pieces) > most // share else [])


def _mend(questions, files, wishes, problem, part, background):
    """(why, the files, the edits). There are no edits if the report was wrong, and None if nobody could correct what is right."""
    text = "\n\n".join(["THE WISHES OF THE DEVELOPER\n" + "\n".join(f"- {wish}" for wish in wishes), f"THE FILES\n{_relevant(files, problem, background)}",
                        f"THE REPORT\n{problem.about}" + "".join(f"\nIt quotes: {quote}" for quote in problem.quotes)])

    def read(answer):
        answer = fit(read_json(answer), REPAIR)
        if not answer["right"]:
            return answer["why"], files, []
        if not answer["edits"]:
            raise ValueError("the report is right, but there are no edits. Correct the mistake, or answer that the report is wrong")
        return answer["why"], edited(files, answer["edits"]), answer["edits"]
    try:
        return questions.ask(part, _talk(MEND, text), read, REPAIR, TRIES)
    except Unusable as error:
        return f"Nobody could correct this. {error}", files, None


def edited(files, edits):
    """The files after these edits, or ValueError if they could do harm or the world does not hold any more."""
    new = dict(files)
    for edit in edits:
        name, old, words = edit["file"], edit["old"], re.sub(r"\r\n?", "\n", edit["new"])
        if not old:
            if name.casefold() in map(str.casefold, new):
                raise ValueError(f"{name[:200]} is there already, perhaps with other capitals, so say in \"old\" which words to replace")
            address = re.fullmatch(r"sites/(.+)\.md", name)
            if not address or file_of(url_of(name), json.loads(new["world.json"])) != name:
                raise ValueError(f"a new file is a page such as sites/www.example.org/news/fog.md and not {name[:200]!r}")
            new[name] = words
            continue
        if name not in new:
            raise ValueError(f"there is no file {name[:200]!r}")
        if (count := new[name].count(old)) != 1:
            raise ValueError(f"{name} has the words {old[:200]!r} {count} times and not once, so quote more or fewer words around them")
        new[name] = new[name].replace(old, words)
    if new == files:
        raise ValueError("these edits change nothing")
    read_world(new)
    if json.loads(new["world.json"]).get("asked") != json.loads(files["world.json"]).get("asked"):
        raise ValueError("the part asked holds what the developer wanted, so it must stay as it is")
    for name, text in new.items():
        if name.endswith(".csv") and text != files[name]:
            products, before = read_products(text), read_products(files[name])
            if len(_lines(text)) != len(products) + 1:  # then each line can be shown and changed alone
                raise ValueError(f"{name} needs one line for each product")
            for title, category, _, _, about in set(products.values()) - set(before.values()):
                for part in (title, category, about):
                    check_form(part)
        if name.endswith(".md") and text != files.get(name):
            title, _, body = text.partition("\n")
            check_form(title.removeprefix("# "))
            check_form(re.sub(r"\A(?:\s*(?:Date|Author):.*\n)*", "", re.sub(r"(?s)\{\{\s*find .*?/find\s*\}\}", "\n\n", body)))
    return new


def _relevant(files, problem, background):
    """The files that somebody needs to judge a problem: all of them if they fit, or else first those that it is about."""
    def seen(text):
        return searchable(FACT.sub(lambda found: facts.get(found[1], found[0]), text))
    texts = {name: text for name, text in files.items() if name != "README.md"}
    if sum(map(len, texts.values())) <= MAX_MATERIAL:
        return "\n\n".join(f"FILE {name}\n{text}" for name, text in texts.items())
    facts, quotes = json.loads(files["world.json"])["facts"], [searchable(quote).partition("\n")[0] for quote in problem.quotes]
    first, second, others = [], [], []
    for name, text in texts.items():
        shown = seen(text)
        if name.endswith(".csv"):  # its lines show the parts of a product in another form
            head, *lines = _lines(text)
            products = {line: [*map(seen, next(csv.reader([line])))] for line in lines}
            named = [line for line, (_, title, *_) in products.items() if any(title.partition("\n")[0] in quote for quote in quotes)]
            near = [line for line, parts in products.items() if any(len(quote) > 5 and quote in part for quote in quotes for part in parts)]
            planned = [line for line in lines if background and (name.split("/")[1], next(csv.reader([line]))[0]) not in background]
            first.append((f"{name}, of which these are only some lines", "\n".join([head, *list(dict.fromkeys(named + near or planned + lines))[:50]])))
        elif name == "world.json":
            first.insert(0, (name, text))
        elif any(quote in shown for quote in quotes) or name in problem.about or url_of(name).removeprefix("https://") in problem.about:
            first.append((name, text))
        else:
            (others if name in background else second).append((name, text))
    parts, room = [], MAX_MATERIAL
    while (waiting := first or second) and room > 1000:
        name, text = waiting.pop(0)
        parts.append(f"FILE {name}\n{text if len(text) <= room // 2 else text[:room // 2] + ' [...]'}")
        room -= len(parts[-1])
    names = "\n".join(name for name, _ in first + second + others)
    return "\n\n".join([*parts, f"NAMES OF OTHER FILES\n{names[:20_000]}"])


def _lines(table):
    """The lines of a table as csv sees them. splitlines() would also break at signs that can stand in a text."""
    return [line for line in table.split("\n") if line]


# ---------------------------------------------------------------- Can the task be done?

def _try(questions, files, world, wishes, number, repaired, tell, background):
    """Let the model do the task as an agent would. Returns (the files, how it went, what is left to do)."""
    for attempt in range(1, TRIALS + 1):
        session = WebSession(world, f"trial-{number}-{attempt}")
        thoughts = _work(questions, session, f"trial {attempt} of round {number}")
        verdict = session.verdict()
        trial = {"passed": verdict.passed, "attempts": attempt, "actions": len(session.events), "doubts": [text for _, text in doubts([{"reply": {"choices": thoughts}}])]}
        tell(f"round {number}, trial {attempt}: {verdict.outcome}")
        if verdict.passed:
            return files, trial, []
        steps = "\n".join(f"{event['tool']} {json.dumps(event['request'], ensure_ascii=False)[:300]} -> {json.dumps(event['response'], ensure_ascii=False)[:300]}"
                          for event in session.events[-60:])
        problem = Problem(f"An agent could not do the task. {'; '.join(f'{name}: {detail}' for name, detail in explain_web(session))}", [], "trial")
        why, files, edits = _mend(questions, files, wishes, Problem(
            f"{problem.about}\nThe report is right if the world is wrong, for example because the pages do not say what the rules want, or because two results are "
            f"right. It is wrong if the agent made a mistake. This is what the agent did:\n{steps}", [], "trial"), f"trial {attempt} of round {number}, why it failed", background)
        if edits:
            repaired.append(_shown(problem, why) | {"edits": edits})
            return files, trial, [_shown(problem, f"This was changed at last and not checked again: {why}")]
    return files, trial, [_shown(problem, f"Nobody has shown that the task can be done. The model that built this world tried {TRIALS} times. The last time: {why}")]


def _work(questions, session, part):
    """An agent without a sandbox. That is safe, because the model can do nothing but call these functions. Returns what it thought and said."""
    messages, thoughts = _talk("Do the task with the tools. Find out what you need on the websites. Use a tool in each step until everything is done, and then say so.", session.task), []
    own, idle = session.definitions(), 0
    answers = any(tool["function"]["name"] == "submit_answer" for tool in own)
    for turn in itertools.count(1):
        message, thought = questions.step(f"{part}, step {turn}", _without_old_pages(messages), OPEN + own)
        thoughts += [thought, message["content"]]
        calls = message.get("tool_calls", [])
        messages += [message] if calls or message["content"].strip() else []  # some services refuse an empty one
        for call in calls:
            try:
                name, inputs = call["function"]["name"], json.loads(call["function"]["arguments"] or "{}")
                result = (_browse(session, inputs["url"], inputs.get("method", "GET"), inputs.get("fields")) if name in ("open_url", "send_form")
                          else json.dumps(session.call(name, **inputs), ensure_ascii=False))
            except (AttributeError, KeyError, RecursionError, TypeError, ValueError) as error:
                result = f"This call cannot be used: {type(error).__name__} {str(error)[:200]}"
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result if len(result) <= MAX_PAGE_SEEN else f"{result[:MAX_PAGE_SEEN]} [...]"})
        idle += not calls
        if session.ended or idle and not answers or idle > 3 or turn > 2 * session.max_actions:  # calls that cannot be used are no actions
            return thoughts
        if not calls:
            messages.append({"role": "user", "content": "Go on with the tools, and finish with submit_answer."})


def _without_old_pages(messages):
    """The messages, but only a note in place of the oldest pages if there are too many. Each step sends all of them again."""
    size, kept = 0, []
    for message in reversed(messages):
        if message["role"] == "tool":
            size += len(message["content"])
            if size > MAX_PAGES_SEEN:
                message = message | {"content": "You have seen this before. Open it again if you need it."}
        kept.append(message)
    return kept[::-1]


def _browse(session, url, method, fields):
    """Open an address and follow it on, as a browser does. Returns the page as text."""
    data = urlencode(fields or {})
    if not re.match(r"\w+://", url):  # as a browser does
        url = f"https://{url}"
    if method == "GET" and data:
        url, data = f"{url}{'&' if '?' in url else '?'}{data}", ""
    reply = session.request(method, url, data)
    for _ in range(5):
        if "location" not in reply:
            break
        url = urljoin(url, reply["location"])
        reply = session.request("GET", url)
    page = reply["body"].partition("<body>")[2] or reply["body"]
    page = re.sub(r'<a href="([^"]*)">(.*?)</a>', lambda link: f"[{link[2]}]({urljoin(url, link[1])})", page, flags=re.S)
    page = re.sub(r"<form([^>]*)>", lambda tag: f"\n(form: {(_attribute(tag[1], 'method') or 'get').upper()} {urljoin(url, _attribute(tag[1], 'action'))}\n", page)
    page = re.sub(r"<input([^>]*)>", lambda tag: f"\nfield {_attribute(tag[1], 'name')} = {_attribute(tag[1], 'value')}\n", page).replace("</form>", ")\n")
    page = html.unescape(re.sub(r"<[^>]*>", "", re.sub(r"<(?:p|li|h1|h2|br|main|title)\b[^>]*>", "\n", page)))
    return f"{url} (status {reply['status']})\n" + "\n".join(line for line in (" ".join(line.split()) for line in page.splitlines()) if line)


def _attribute(tag, name):
    found = re.search(rf'\b{name}="([^"]*)"', tag)
    return found[1] if found else ""


# ---------------------------------------------------------------- The folder

def _readme(request, report):
    """For people. Riftis never shows it to an agent."""
    def points(items):
        return "\n".join(f"- {' '.join(CONTROL.sub(' ', item).split())[:2000]}" for item in items)[:400_000] or "- None"  # a file has a limit
    return "\n\n".join([
        f"# {'A finished world' if report['finished'] else 'NOT FINISHED'}", f"## The request\n\n{request.strip()}",
        "## Wishes\n\n" + points([f"{'Kept' if one['kept'] else 'NOT KEPT'}: {one['wish']} ({'; '.join([one['proof'], *one['counted']])})" for one in report["wishes"]]),
        "## Sentences without a wish\n\n" + points([f"{one['sentence']} ({one['why']})" for one in report["no_wishes"]]),
        "## Decided without the request\n\n" + points(report["assumptions"]),
        "## Problems that are left\n\n" + points([f"{one['problem']} {one['why']}" for one in report["left"]]),
        "## Reports that the model judged to be wrong\n\n" + points([f"{one['problem']} {' / '.join(one['quotes'])} ({one['why']})" for one in report["judged_wrong"]])]) + "\n"


def save(files, folder):
    """Write the world and read it back. The folder does not stay behind if that does not work."""
    folder, expected = Path(folder).resolve(), read_world(files).digest
    folder.mkdir(parents=True)  # only if it is not there yet, so everything in it is ours
    try:
        for name, text in files.items():
            file = folder.joinpath(*name.split("/"))
            if not file.resolve().is_relative_to(folder):
                raise ValueError(f"{name!r} would be outside the folder")
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, "utf-8", newline="\n")
        world = load_world(folder)
        if world.digest != expected:
            raise ValueError("the files are not what was written")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return world

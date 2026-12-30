"""The tools that a developer describes in world.json: their inputs, which reply the agent gets when, and what they remember.

A tool is only a list of replies and never code, because a world can come from someone else. The tools of a world share
one memory: named lists of records, which a reply can find, add, change and remove.
"""
import datetime
import itertools
import json
import math
import re
from dataclasses import dataclass, replace

from .checks import Problems, check_parts, check_time, read_dict, read_number, read_text
from .sites import as_text, fill_around, read_time

TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}
SAMPLES = {"string": "-", "integer": 1, "number": 1, "boolean": False, "array": [], "object": {}}
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")  # what the services of language models accept
TAKEN = {"submit_answer", "wait_until"}
MAX_TOOLS, MAX_INPUTS, MAX_REPLIES, MAX_DEPTH, MAX_TIMES = 100, 20, 10_000, 20, 10_000
MAX_LISTS, MAX_RECORDS, MAX_STEPS, MAX_ACTING, MAX_MARKS, MAX_AMOUNT, MAX_LATER = 50, 10_000, 20, 200, 50, 10 ** 15, 200
MAX_MEMORY = 5_000_000  # characters at the start, and as many that an agent can add
MAX_RECORD = 100_000  # characters of one record, because a reply can show its fields many times
# What a reply can hold besides text: an input of this call, the records that it found, a new code such as K7Q2M9XA, or the time.
MARK = re.compile(r"\{\{\s*(input\.\w+|found(?:\.\w+)?|new_id|now)\s*\}\}")
STEPS = ("add", "set", "take", "give", "remove")
_numbers = itertools.count()  # of the records. No number is used twice, and nobody sees them


def definition(name, description, types, required):
    """A tool as language models want it described, in the format of OpenAI's chat completions."""
    inputs = {key: {"type": kind} | ({"items": {}} if kind == "array" else {}) for key, kind in types.items()}
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": inputs, "required": list(required)}}}


@dataclass(frozen=True)
class Answer:
    wanted: dict  # the inputs that this reply is for
    start: datetime.datetime
    times: int | None  # how often it can be given
    reply: dict
    find: tuple | None = None  # (list, the fields that a record must have)
    steps: tuple = ()  # what it does to the memory: (one of STEPS, list, the fields that a record must have, fields)
    lost: bool = False  # the action went through, but the agent gets only an error

    @property
    def works(self):
        return self.lost or not self.reply.get("error")

    @property
    def always_possible(self):
        return not self.find and all(kind == "add" for kind, *_ in self.steps)

    def act(self, given, memory, new_id, now):
        """(the memory afterwards, the reply, the records that it wrote), or None if this reply does not fit the memory now."""
        found = {}

        def look(mark):
            source, _, name = mark.partition(".")
            if source == "input":
                return given[name]
            if source == "new_id":
                return new_id
            if source == "now":
                return f"{now:%Y-%m-%d %H:%M}"
            return next(iter(found.values())).get(name) if name else [*found.values()]
        if self.find:
            name, where = self.find
            # An optional input that the agent leaves out does not narrow the search.
            left_out = {field for field, value in where.items() if any(mark.startswith("input.") and look(mark) is None for mark in _marks(value))}
            found = _matching(memory[name], {field: value for field, value in where.items() if field not in left_out}, look)
            if not found:
                return None
        memory, written = dict(memory), []
        for kind, name, where, fields in self.steps:
            if kind == "add":
                changed = {next(_numbers): _expand(fields, look)}
            else:
                changed = {number: _changed(record, kind, _expand(fields, look)) for number, record in _matching(memory[name], where, look).items()}
                if not changed or None in changed.values():
                    return None
            if kind == "remove":
                memory[name] = {number: record for number, record in memory[name].items() if number not in changed}
            else:
                memory[name] = memory[name] | changed
                written += changed.values()
        if found:  # as they are now, or as they were when they were removed
            found = {number: memory[name].get(number, record) for name in [self.find[0]] for number, record in found.items()}
        return memory, _expand(self.reply, look), written


@dataclass(frozen=True)
class OwnTool:
    name: str
    description: str
    types: dict  # input: type
    optional: frozenset
    answers: tuple

    def definition(self):
        return definition(self.name, self.description, self.types, [key for key in self.types if key not in self.optional])

    def bind(self, args, kwargs):
        """The inputs of a call by name, or a TypeError. Python's own check refuses names such as from and class."""
        names = sorted(self.types, key=self.optional.__contains__)  # the optional ones last
        given = dict(zip(names, args)) | kwargs
        if len(given) < len(args) + len(kwargs) or given.keys() - self.types.keys() or self.types.keys() - self.optional - given.keys():
            raise TypeError("the inputs do not fit")
        return dict.fromkeys(names) | given

    def wrong(self, given):
        """What is wrong with these inputs, or nothing."""
        for key, value in given.items():
            kind = self.types[key]
            if value is None and key in self.optional:
                continue
            if not isinstance(value, TYPES[kind]) or isinstance(value, bool) != (kind == "boolean"):
                return f"{key} must be of the type {kind}"
            if not _is_plain(value):  # it could come back in a reply
                return f"{key} is nested too deeply or has a number that is not finite"
        return ""

    def pick(self, given, now, used, memory, new_id=""):
        """The number of the first reply that fits, and what it does. `used` says how often each was given."""
        return next((number, done) for number, answer in enumerate(self.answers) if answer.start <= now and _fits(answer.wanted, given)
                    and (answer.times is None or used[self.name, number] < answer.times) and (done := answer.act(given, memory, new_id, now)))

    def suggest(self, answer, memory):
        """Inputs that find a record now, such as the code of a booking."""
        given = {}
        for name, where in [*filter(None, [answer.find]), *((name, where) for _, name, where, _ in answer.steps)]:
            asked = {field: mark[1].partition(".")[2] for field, value in where.items()
                     if isinstance(value, str) and (mark := MARK.fullmatch(value)) and mark[1].startswith("input.")}
            fixed = {field: value for field, value in where.items() if not any(_marks(value))}
            record = next((record for record in memory[name].values() if _fits(fixed, record) and asked.keys() <= record.keys()), {})
            given = {key: record[field] for field, key in asked.items() if record} | given
        return given

    def read_inputs(self, values, where, fill):
        """Some inputs that world.json names."""
        if unknown := sorted(read_dict(values, where).keys() - self.types.keys()):
            raise ValueError(f"{where}: {self.name} has no input {unknown[0][:50]!r}")
        found = _filled(values, fill, where)
        if problem := self.wrong(found):
            raise ValueError(f"{where}: {problem}")
        return found


@dataclass(frozen=True)
class Use:
    """What a rule says about a tool: which inputs, and how often."""
    tool: OwnTool
    wanted: dict
    times: int | None

    def fits(self, name, given):
        return name == self.tool.name and _fits(self.wanted, given)

    def __str__(self):
        return self.tool.name + (f" with {ascii(self.wanted)[:200]}" if self.wanted else "")


def _fits(wanted, given):
    return all(key in given and given[key] == value for key, value in wanted.items())


def _matching(records, where, look=None):
    """The records that have all these fields."""
    wanted = _expand(where, look)
    return {number: record for number, record in records.items() if _fits(wanted, record)}


def _changed(record, kind, fields):
    """The record after this step, or None if it has not enough to take."""
    if kind == "set":
        return record | fields
    if kind == "remove":
        return record
    changed = dict(record)
    for field, amount in fields.items():
        have = record.get(field)
        if not _is_number(have) or not _is_number(amount) or not 0 < amount <= MAX_AMOUNT:
            return None
        left = have - amount if kind == "take" else have + amount
        if not 0 <= left <= MAX_AMOUNT:
            return None
        changed[field] = round(left, 9) if isinstance(left, float) else left  # 0.3 and not 0.30000000000000004
    return changed


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_plain(value, depth=MAX_DEPTH):
    if isinstance(value, (list, dict)):
        return depth > 0 and all(_is_plain(item, depth - 1) for item in (value.values() if isinstance(value, dict) else value))
    return not isinstance(value, float) or math.isfinite(value)


def _marks(value):
    """The names of all marks in this value."""
    if isinstance(value, str):
        yield from MARK.findall(value)
    elif isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from _marks(item)


def _expand(value, look):
    """The same value with what its marks stand for. What comes in is never expanded again, so an agent cannot add marks."""
    if isinstance(value, str):
        if whole := MARK.fullmatch(value):
            return look(whole[1])  # a number stays a number
        return MARK.sub(lambda mark: as_text(look(mark[1])), value)
    if isinstance(value, list):
        return [_expand(item, look) for item in value]
    if isinstance(value, dict):
        return {key: _expand(item, look) for key, item in value.items()}
    return value


def _values(inputs, names):
    """These inputs as text, so that they can be looked up. 2.0 is the same number as 2."""
    return json.dumps([int(value) if isinstance(value, float) and value.is_integer() else value for value in map(inputs.get, names)], sort_keys=True)


def _filled(value, fill, where, depth=MAX_DEPTH):
    """The same value with the facts in its texts."""
    if not depth:
        raise ValueError(f"{where} is nested too deeply")
    if isinstance(value, str):
        return fill(value, where)
    if isinstance(value, list):
        return [_filled(item, fill, where, depth - 1) for item in value]
    if isinstance(value, dict):
        if any("{{" in key for key in value):
            raise ValueError(f"{where}: a fact can stand in a text, but not in the name of a part")
        return {key: _filled(item, fill, where, depth - 1) for key, item in value.items()}
    return value


def read_memory(specs, fill):
    """The lists that the tools share, with the records that are there from the start."""
    if len(read_dict(specs, "memory")) > MAX_LISTS:
        raise ValueError(f"the memory has at most {MAX_LISTS} lists")
    memory, problems = {}, Problems()
    for name, records in specs.items():
        with problems.within():
            if not NAME.fullmatch(name) or not isinstance(records, list):
                raise ValueError(f"memory: a list looks like \"bookings\": [], with a name of letters, digits and _. This is not one: {ascii(name)[:70]}")
            where = f"memory: {name}"
            memory[name] = {next(_numbers): _filled(read_dict(record, f"{where}: a record"), fill, where) for record in records}
            if not all(map(_is_plain, memory[name].values())):
                raise ValueError(f"{where} has a number that is not finite")
            if any(len(json.dumps(record)) > MAX_RECORD for record in memory[name].values()):
                raise ValueError(f"{where} has a record of more than {MAX_RECORD} characters")
    problems.stop()
    if sum(map(len, memory.values())) > MAX_RECORDS or len(json.dumps(memory)) > MAX_MEMORY:
        raise ValueError(f"the memory has at most {MAX_RECORDS} records and {MAX_MEMORY // 10 ** 6} MB at the start")
    return memory


def read_tools(specs, start, end, fill, memory):
    """The tools by name. Refuses one that could never do what it says."""
    if len(read_dict(specs, "tools")) > MAX_TOOLS:
        raise ValueError(f"a world has at most {MAX_TOOLS} tools")
    tools, problems = {}, Problems()
    for name, spec in specs.items():
        with problems.within():
            tools[name] = _tool(name, spec, start, end, fill, memory)
    problems.stop()
    answers = [(tool, answer) for tool in tools.values() for answer in tool.answers]
    if len(answers) > MAX_REPLIES:
        raise ValueError(f"the tools of a world have at most {MAX_REPLIES} replies in all")
    if sum(bool(answer.find or answer.steps) for _, answer in answers) > MAX_ACTING:
        raise ValueError(f"at most {MAX_ACTING} replies of a world can use find or do")
    return tools


def _sources(answers, memory):
    """Where each field of each list can get its value from: {(list, field): [(tool, answer, value or mark), ...]}."""
    found = {}
    for name, records in memory.items():
        for record in records.values():
            for field, value in record.items():
                found.setdefault((name, field), []).append((None, None, value))
    for tool, answer in answers:
        for kind, name, _, fields in answer.steps:
            if kind in ("add", "set"):
                for field, value in fields.items():
                    found.setdefault((name, field), []).append((tool, answer, value))
    return found


def check_fields(tools, memory, on_pages):
    """Refuse a field or a list that nothing uses or fills, and an amount that is not always a number. Each would be a tool that never works.
    `on_pages` are the lists that a page shows."""
    answers = [(tool, answer) for tool in tools.values() for answer in tool.answers]
    sources, used, numbers, amounts, problems = _sources(answers, memory), set(on_pages), [], set(), Problems()
    for tool, answer in answers:
        named = [(answer.find[0], field) for field in answer.find[1]] if answer.find else []
        used |= {name for _, name, _, _ in answer.steps} | ({answer.find[0]} if answer.find else set())
        for kind, name, where, fields in answer.steps:
            named += [(name, field) for field in where]
            if kind in ("take", "give"):
                named += [(name, field) for field in fields]
                numbers += [(tool, answer, value) for value in fields.values()]
                amounts |= {(name, field) for field in fields}
        named += [(answer.find[0], mark.partition(".")[2]) for mark in _marks([answer.reply, [[where, fields] for _, _, where, fields in answer.steps]])
                  if mark.startswith("found.")]
        for name, field in named:
            if (name, field) not in sources:
                problems.note(f"{tool.name}: no record of {name} ever has the field {field[:50]!r}")
    for name in sorted(memory.keys() - used):
        problems.note(f"no tool or page uses the list {name} of the memory. Leave this list out, or let a tool or a page use it")
    problems.stop()
    for key in amounts:
        numbers += sources[key]
    while numbers:
        check_time()
        tool, answer, value = numbers.pop()
        mark = isinstance(value, str) and MARK.fullmatch(value)
        source, _, name = mark[1].partition(".") if mark else ("", "", "")
        if source == "found" and name:
            if (key := (answer.find[0], name)) not in amounts:
                amounts.add(key)
                numbers += sources[key]
        elif not (_is_number(value) or source == "input" and tool.types[name] in ("integer", "number") and name not in tool.optional):
            problems.note(f"take and give need numbers, but here an amount or a field can be {ascii(value)[:70]}")
    problems.stop()


def _answer(given, where, tool, start, end, fill, memory):
    """One reply of a tool."""
    first = read_time(given["from"], f"{where}: from") if "from" in given else start
    if first >= end:
        raise ValueError(f"{where} is from {given['from']}, when this world is already over. days sets how long it lasts")
    find, steps = _find(given["find"], where, memory, fill) if "find" in given else None, _steps(given.get("do", []), where, memory, fill)
    reply = _with_marks(read_dict(given["reply"], f"{where}: reply"), fill, where)
    if reply.keys() & {"tick", "_clock"}:
        raise ValueError(f"{where}: Riftis uses the names tick and _clock itself")
    inside, others = list(_marks(find and find[1])), list(_marks([reply, [[wanted, fields] for _, _, wanted, fields in steps]]))
    if len(inside + others) > MAX_MARKS or others.count("found") > 1:
        raise ValueError(f"{where} has more than {MAX_MARKS} marks such as {{{{input.name}}}}, or {{{{found}}}} more than once")
    for mark in inside + others:
        source, _, key = mark.partition(".")
        if source == "input" and key not in tool.types:
            raise ValueError(f"{where}: {tool.name} has no input {key[:50]!r}")
        if source != "input" and mark in inside:
            raise ValueError(f"{where}: find can use inputs, but not {mark[:50]}")
        if source == "found" and not find:
            raise ValueError(f"{where}: {mark[:50]} needs a find")
    if "lost" in given and (given["lost"] is not True or not steps or not reply.get("error")):
        raise ValueError(f"{where}: lost can only be true, in a reply that has an error and something in do")
    return Answer(tool.read_inputs(given.get("if", {}), f"{where}: if", fill), max(first, start),
                  read_number(given["times"], f"{where}: times", MAX_TIMES) if "times" in given else None, reply, find, steps, "lost" in given)


def read_later(specs, start, end, fill, memory):
    """What happens by itself, in the order of time: the replies of a tool that nobody can call."""
    if not isinstance(specs, list) or len(specs) > MAX_LATER:
        raise ValueError(f"later must be a list with at most {MAX_LATER} changes")
    nobody, answers, problems = OwnTool("later", "", {}, frozenset(), ()), [], Problems()
    for number, change in enumerate(specs, 1):
        where = f"later: number {number}"
        with problems.within():
            check_parts(change, {"from", "do"}, {"from", "find", "do"}, where)
            answers.append(_answer(change | {"reply": {}}, where, nobody, start, end, fill, memory))
            if not answers[-1].steps or read_time(change["from"], where) <= start:
                raise ValueError(f"{where} needs at least one step in do, and a time after the start of this world")
    problems.stop()
    if sum(len(answer.steps) for answer in answers) > 2 * MAX_LATER:  # all of them can happen in one wait of the agent
        raise ValueError(f"later: the changes have at most {2 * MAX_LATER} steps in all")
    return replace(nobody, answers=tuple(sorted(answers, key=lambda answer: answer.start)))


def _tool(name, spec, start, end, fill, memory):
    if name in TAKEN:
        raise ValueError(f"leave out the tool {name}, because Riftis itself gives it to the agent")
    if not NAME.fullmatch(name):
        raise ValueError(f"a tool has a name of up to 64 letters, digits and _, but not {ascii(name)[:70]}")
    check_parts(spec, {"description", "inputs", "replies"}, {"description", "inputs", "replies"}, name)
    types, optional, problems = {}, set(), Problems()
    for key, kind in read_dict(spec["inputs"], f"{name}: inputs").items():
        with problems.within():
            kind = read_text(kind, f"{name}: the type of an input")
            if not NAME.fullmatch(key) or kind.removesuffix("?") not in TYPES:
                raise ValueError(f"{name}: an input looks like \"seats\": \"integer\", and its type is one of {', '.join(TYPES)}, "
                                 f"with a ? if the agent can leave it out. This is not one: {ascii(key)[:70]}: {ascii(kind)[:30]}")
            types[key] = kind.removesuffix("?")
            if kind.endswith("?"):
                optional.add(key)
    problems.stop()
    if len(types) > MAX_INPUTS:
        raise ValueError(f"{name}: a tool has at most {MAX_INPUTS} inputs")
    tool = OwnTool(name, fill(read_text(spec["description"], f"{name}: description", lines=True), name), types, frozenset(optional), ())
    if not isinstance(spec["replies"], list) or not 1 <= len(spec["replies"]) <= MAX_REPLIES:
        raise ValueError(f"{name}: replies must be a list with at least one reply, and at most {MAX_REPLIES}")
    answers, always = [], {}  # names of inputs: {their values: from when on an earlier reply fits these every time}
    for number, given in enumerate(spec["replies"], 1):
        where = f"{name}: reply {number}"
        with problems.within():
            check_parts(given, {"reply"}, {"if", "from", "times", "find", "do", "lost", "reply"}, where)
            answer = _answer(given, where, tool, start, end, fill, memory)
            for names, taken in always.items():
                if answer.wanted.keys() >= set(names) and taken.get(_values(answer.wanted, names), end) <= answer.start:
                    raise ValueError(f"{where} can never be given, because an earlier reply fits every time")
            if answer.times is None and answer.always_possible:
                taken, values = always.setdefault(tuple(sorted(answer.wanted)), {}), _values(answer.wanted, sorted(answer.wanted))
                taken[values] = min(answer.start, taken.get(values, end))
            answers.append(answer)
    problems.stop()
    if spec["replies"][-1].keys() - {"reply", "do"} or not answers[-1].always_possible:
        raise ValueError(f"{name}: the last reply must be for everything else, so without if, from, times and find, and it can only add to the memory")
    return OwnTool(name, tool.description, types, tool.optional, tuple(answers))


def _with_marks(value, fill, where):
    """The same value with the facts in its texts. The marks stay as they are, until the agent calls the tool."""
    return _filled(value, lambda text, where: fill_around(MARK, text, lambda part: fill(part, where)), where)


def _find(spec, where, memory, fill):
    check_parts(spec, {"in"}, {"in", "where"}, f"{where}: find")
    return _list(spec, where, memory), _with_marks(read_dict(spec.get("where", {}), f"{where}: where"), fill, where)


def _list(spec, where, memory):
    name = read_text(spec["in"], f"{where}: in")
    if name not in memory:
        raise ValueError(f"{where}: the memory has no list {name[:50]!r}")
    return name


def _steps(specs, where, memory, fill):
    if not isinstance(specs, list) or len(specs) > MAX_STEPS:
        raise ValueError(f"{where}: do must be a list with at most {MAX_STEPS} steps")
    steps = []
    for spec in specs:
        kinds = [kind for kind in STEPS if kind in read_dict(spec, f"{where}: a step of do")]
        if len(kinds) != 1:
            raise ValueError(f"{where}: a step of do has exactly one of {', '.join(STEPS)}")
        kind = kinds[0]
        check_parts(spec, {kind, "in"}, {kind, "in"} if kind == "add" else {kind, "in", "where"}, f"{where}: {kind}")
        if kind == "remove" and spec[kind] is not True:
            raise ValueError(f"{where}: remove must be true. where says which records")
        fields = {} if kind == "remove" else _with_marks(read_dict(spec[kind], f"{where}: {kind}"), fill, where)
        if not fields and kind != "remove":
            raise ValueError(f"{where}: {kind} needs at least one field")
        steps.append((kind, _list(spec, where, memory), _with_marks(read_dict(spec.get("where", {}), f"{where}: where"), fill, where), fields))
    return tuple(steps)


@dataclass(frozen=True)
class End:
    """What a rule says about the memory at the end: which records, and how many."""
    name: str
    where: dict
    number: int | None

    def count(self, memory):
        return len(_matching(memory[self.name], self.where))

    def __str__(self):
        return f"records in {self.name}" + (f" with {ascii(self.where)[:200]}" if self.where else "")


def known_fields(tools, memory):
    return _sources([(tool, answer) for tool in tools.values() for answer in tool.answers], memory).keys()


def read_end(value, known, memory, fill):
    """Read the value of a rule such as {"at_end": {"in": "bookings", "where": {"seats": 2}, "number": 1}}."""
    check_parts(value, {"in"}, {"in", "where", "number"}, "at_end")
    name = _list(value, "at_end", memory)
    where = _filled(read_dict(value.get("where", {}), "at_end: where"), fill, "at_end")
    if absent := [field for field in where if (name, field) not in known]:
        raise ValueError(f"at_end: no record of {name} ever has the field {absent[0][:50]!r}")
    return End(name, where, read_number(value["number"], "at_end: number", 10 ** 6, 0) if "number" in value else None)


def read_use(value, tools, kind, fill):
    """Read the value of a rule such as {"called": {"tool": "send_mail", "with": {"to": "mira"}, "times": 1}}."""
    check_parts(value, {"tool"}, {"tool", "with", "times"} if kind == "called" else {"tool", "with"}, kind)
    tool = tools.get(read_text(value["tool"], f"{kind}: tool"))
    if not tool:
        raise ValueError(f"{kind}: this world has no tool {value['tool'][:70]!r}")
    return Use(tool, tool.read_inputs(value.get("with", {}), f"{kind}: with", fill),
               read_number(value["times"], f"{kind}: times", 100) if "times" in value else None)

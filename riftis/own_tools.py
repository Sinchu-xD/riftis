"""The tools that a developer describes in world.json: their inputs, and which reply the agent gets when.

A tool is only a list of replies and never code, because a world can come from someone else.
"""
import datetime
import json
import re
from dataclasses import dataclass

from .checks import check_parts, read_dict, read_number, read_text
from .sites import read_time

TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}
SAMPLES = {"string": "-", "integer": 0, "number": 0, "boolean": False, "array": [], "object": {}}
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")  # what the services of language models accept
TAKEN = {"submit_answer", "wait_until"}
MAX_TOOLS, MAX_INPUTS, MAX_REPLIES, MAX_DEPTH, MAX_TIMES = 100, 20, 10_000, 20, 10_000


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

    @property
    def works(self):
        return not self.reply.get("error")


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
        return ""

    def pick(self, given, now, used):
        """The number of the first reply that fits. `used` says how often each was given."""
        return next(number for number, answer in enumerate(self.answers) if answer.start <= now and _fits(answer.wanted, given)
                    and (answer.times is None or used[self.name, number] < answer.times))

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


def read_tools(specs, start, end, fill):
    if len(read_dict(specs, "tools")) > MAX_TOOLS:
        raise ValueError(f"a world has at most {MAX_TOOLS} tools")
    tools = {name: _tool(name, spec, start, end, fill) for name, spec in specs.items()}
    if sum(len(tool.answers) for tool in tools.values()) > MAX_REPLIES:
        raise ValueError(f"the tools of a world have at most {MAX_REPLIES} replies in all")
    return tools


def _tool(name, spec, start, end, fill):
    if not NAME.fullmatch(name) or name in TAKEN:
        raise ValueError(f"a tool has a name of up to 64 letters, digits and _, but not {ascii(name)[:70]}")
    check_parts(spec, {"description", "inputs", "replies"}, {"description", "inputs", "replies"}, name)
    types, optional = {}, set()
    for key, kind in read_dict(spec["inputs"], f"{name}: inputs").items():
        kind = read_text(kind, f"{name}: the type of an input")
        if not NAME.fullmatch(key) or kind.removesuffix("?") not in TYPES:
            raise ValueError(f"{name}: an input looks like \"seats\": \"integer\", and its type is one of {', '.join(TYPES)}, "
                             f"with a ? if the agent can leave it out. This is not one: {ascii(key)[:70]}: {ascii(kind)[:30]}")
        types[key] = kind.removesuffix("?")
        if kind.endswith("?"):
            optional.add(key)
    if len(types) > MAX_INPUTS:
        raise ValueError(f"{name}: a tool has at most {MAX_INPUTS} inputs")
    tool = OwnTool(name, fill(read_text(spec["description"], f"{name}: description", lines=True), name), types, frozenset(optional), ())
    if not isinstance(spec["replies"], list) or not 1 <= len(spec["replies"]) <= MAX_REPLIES:
        raise ValueError(f"{name}: replies must be a list with at least one reply, and at most {MAX_REPLIES}")
    answers, always = [], {}  # names of inputs: {their values: from when on an earlier reply fits these every time}
    for number, given in enumerate(spec["replies"], 1):
        where = f"{name}: reply {number}"
        check_parts(given, {"reply"}, {"if", "from", "times", "reply"}, where)
        first = read_time(given["from"], f"{where}: from") if "from" in given else start
        if first >= end:
            raise ValueError(f"{where} is from {given['from']}, when this world is already over. days sets how long it lasts")
        reply = _filled(read_dict(given["reply"], f"{where}: reply"), fill, where)
        if reply.keys() & {"tick", "_clock"}:
            raise ValueError(f"{where}: Riftis uses the names tick and _clock itself")
        answer = Answer(tool.read_inputs(given.get("if", {}), f"{where}: if", fill), max(first, start),
                        read_number(given["times"], f"{where}: times", MAX_TIMES) if "times" in given else None, reply)
        for names, taken in always.items():
            if answer.wanted.keys() >= set(names) and taken.get(_values(answer.wanted, names), end) <= answer.start:
                raise ValueError(f"{where} can never be given, because an earlier reply fits every time")
        if answer.times is None:
            taken, values = always.setdefault(tuple(sorted(answer.wanted)), {}), _values(answer.wanted, sorted(answer.wanted))
            taken[values] = min(answer.start, taken.get(values, end))
        answers.append(answer)
    if spec["replies"][-1].keys() != {"reply"}:
        raise ValueError(f"{name}: the last reply must be for everything else, so without if, from and times")
    return OwnTool(name, tool.description, types, tool.optional, tuple(answers))


def read_use(value, tools, kind, fill):
    """Read the value of a rule such as {"called": {"tool": "send_mail", "with": {"to": "mira"}, "times": 1}}."""
    check_parts(value, {"tool"}, {"tool", "with", "times"} if kind == "called" else {"tool", "with"}, kind)
    tool = tools.get(read_text(value["tool"], f"{kind}: tool"))
    if not tool:
        raise ValueError(f"{kind}: this world has no tool {value['tool'][:70]!r}")
    return Use(tool, tool.read_inputs(value.get("with", {}), f"{kind}: with", fill),
               read_number(value["times"], f"{kind}: times", 100) if "times" in value else None)

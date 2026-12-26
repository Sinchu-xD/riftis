"""Ask a language model until it gives an answer that can be used, and keep the answers, so that a stopped job can go on."""
import functools
import hashlib
import itertools
import json
import re
import threading
import time

from .checks import no_repeats
from .model import BudgetSpent, ModelFailed, TimeUp

ANSWER_TOKENS = 32_000  # that the model may use to think and to answer
SECONDS, WAITS = 900, (5, 30)  # for one call, and before each new try if the service did not work
MAX_REASON, MAX_EARLIER = 4000, 300  # characters of what is wrong with an answer, and of what was wrong with one before
KINDS = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}


class NoAnswer(Exception):
    """The model gave no answer that can be used, or could not be asked."""


class Unusable(NoAnswer):
    """The model answered each time, but never in a way that can be used. Everything else can go on."""


class Questions:
    def __init__(self, model, file=None, wait=time.sleep, tell=lambda text: None):
        """`file` keeps each answer that could be used. A new object with the same file does not ask for it again.
        `tell` hears why an answer could not be used, because each new one costs money."""
        self.model, self._file, self._wait, self._tell, self._kept, self._lock = model, file, wait, tell, {}, threading.Lock()
        self.stopped = False  # then it asks nothing new, also not from another thread
        if file and file.exists():
            text = file.read_text("utf-8", errors="replace")
            if text and not text.endswith("\n"):  # the job was killed while it wrote this line, so the next one must not become a part of it
                with file.open("a", encoding="utf-8", newline="\n") as end:
                    end.write("\n")
            for line in text.splitlines():
                try:
                    key, message = json.loads(line)
                    self._kept[key] = message
                except (TypeError, ValueError):
                    continue  # a part of a line, and that question is asked again

    def ask(self, part, messages, read, schema=None, tries=3, merge=None, again="Correct this, and give the whole answer again."):
        """What `read` makes of the answer. If it raises an error, the model is told why and asked again.

        With `merge`, the model may then give only what changes: merge(the answer so far, the new one) is the whole answer.
        """
        body = {"messages": messages, "max_completion_tokens": ANSWER_TOKENS}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}
        key, problem, said, earlier, so_far = self._key(part, body), "", [], [], ""
        if key in self._kept:
            try:
                return read(self._kept[key]["content"])
            except (ArithmeticError, AttributeError, LookupError, RecursionError, TypeError, ValueError):
                pass  # it was kept by another version of Riftis
        for left in reversed(range(tries)):
            message, ended = self._call(part, body | {"messages": messages + said})
            content = answer = message.get("content")
            try:
                if ended not in (None, "stop"):  # such as length, or a refusal
                    raise ValueError(f"it ended with {str(ended)[:50]}" + (", so give a shorter one" if ended == "length" else ""))
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("it is empty")
                if merge:
                    content = so_far = merge(so_far, content)
                found = read(content)
            except (ArithmeticError, AttributeError, LookupError, RecursionError, TypeError, ValueError) as error:
                last, problem = problem, str(error) if type(error) is ValueError else f"{type(error).__name__} {error}"
                before = "".join(f"\n- {one}" for one in earlier if one != problem[:MAX_EARLIER])  # or it would make them again
                earlier = list(dict.fromkeys([*earlier, problem[:MAX_EARLIER]]))
                self._keep(f"refused: {part}", {"content": answer, "why": problem})  # nobody asks for this key, but a person can read why
                content = so_far or content
                said = [{"role": "assistant", "content": content}, {"role": "user", "content": (
                    f"This answer cannot be used{', and the last change did not solve it' if problem == last else ''}: {problem[:MAX_REASON]}\n{again if so_far or not merge else 'Correct this, and give the whole answer again.'}"
                    + (f"\nAnswers before it had these mistakes, so do not make them again:{before}" if before else ""))}] if isinstance(content, str) and content.strip() else []
                if left:
                    self._tell(f"{part}: asking again, because this answer cannot be used: {printable(problem)[:300]}")
                continue
            self._keep(key, {"content": content})
            return found
        raise Unusable(f"{part}: the answer of the model cannot be used: {printable(problem)[:300]}")

    def step(self, part, messages, tools):
        """(the next message of a model that uses tools, what it thought before)."""
        body = {"messages": messages, "tools": tools, "max_completion_tokens": ANSWER_TOKENS}
        key = self._key(part, body)
        if key not in self._kept:
            message, _ = self._call(part, body)
            texts = {name: message[name] if isinstance(message.get(name), str) else "" for name in ("content", "reasoning_content", "reasoning")}
            self._keep(key, {"said": {"role": "assistant", "content": texts["content"]} | _calls(message.get("tool_calls")),
                             "thoughts": texts["reasoning_content"] or texts["reasoning"]})
        return self._kept[key]["said"], self._kept[key]["thoughts"]

    def _key(self, part, body):
        return hashlib.sha256(json.dumps([self.model.name, part, body], sort_keys=True).encode()).hexdigest()

    def _keep(self, key, message):
        with self._lock:
            self._kept[key] = message
            if self._file:
                with self._file.open("a", encoding="utf-8", newline="\n") as file:
                    file.write(json.dumps([key, message]) + "\n")

    def _call(self, part, body):
        """(the message of the model, why it ended)."""
        problem = ""
        for pause in (0, *WAITS):
            if self.stopped:
                raise NoAnswer(f"{part}: this was stopped")
            if pause:
                self._wait(pause)
            try:
                status, reply = self.model.call("/v1/chat/completions", body, SECONDS)
            except (ModelFailed, TimeUp) as error:
                problem = f"the model service did not work: {ascii(error.__cause__ or str(error) or 'no answer in time')[:200]}"
                continue
            except BudgetSpent:
                raise NoAnswer(f"{part}: the token limit was reached. Allow more with --model-tokens") from None
            if status != 200:
                raise NoAnswer(f"{part}: {reply['error']['message']} ({ascii(reply['error']['code'])})")
            try:
                choice = reply["choices"][0]
                return {**choice["message"]}, choice.get("finish_reason")
            except (AttributeError, LookupError, TypeError) as error:
                problem = f"the answer of the model cannot be used: {type(error).__name__} {ascii(str(error))[:100]}"
        raise NoAnswer(f"{part}: {problem}")


def printable(text):
    """The text without signs that could change a terminal. A model wrote a part of it."""
    return "".join(sign if sign.isprintable() else " " for sign in str(text))


def _calls(calls):
    """The tool calls that have the usual form. A service would refuse to read any other when it gets them back."""
    good = []
    for number, call in enumerate(calls if isinstance(calls, list) else (), 1):
        function = call.get("function") if isinstance(call, dict) else None
        if isinstance(function, dict) and isinstance(function.get("name"), str):
            inputs = function.get("arguments")
            good.append({"id": call["id"] if isinstance(call.get("id"), str) else f"call_{number}", "type": "function", "function": {
                "name": function["name"], "arguments": inputs if isinstance(inputs, str) else json.dumps(inputs or {})}})
    return {"tool_calls": good} if good else {}


def read_json(text):
    """The object in an answer. Some models put it between ``` lines or write a sentence before it."""
    if "{" not in text or "}" not in text:
        raise ValueError("it has no JSON object")
    text = text[text.index("{"):text.rindex("}") + 1]
    read = functools.partial(json.loads, object_pairs_hook=no_repeats)
    try:
        try:
            return read(text)
        except json.JSONDecodeError as error:
            if error.msg != "Extra data":
                raise
            if re.fullmatch(r"[}\s]*", text[error.pos:]):  # one bracket too many
                return read(text[:error.pos])
            if not re.match(r',\s*"', text[error.pos:]):
                raise
            return read(text[:error.pos].rstrip()[:-1] + text[error.pos:])  # {"a": {}}, "b": {}} was closed too early
    except json.JSONDecodeError as error:
        text = error.doc
        near = f"{text[max(error.pos - 60, 0):error.pos]!r} and before {text[error.pos:error.pos + 60]!r}"
        raise ValueError(f"the JSON {'goes on after its end' if error.msg == 'Extra data' else 'is broken'} after {near}. It must be one complete object ({error.msg})") from None
    except RecursionError:
        raise ValueError("it is nested too deeply") from None


def form(parts):
    """The JSON schema of an object that has all these parts and no others."""
    return {"type": "object", "additionalProperties": False, "required": list(parts), "properties": parts}


def list_of(parts):
    return {"type": "array", "items": form(parts)}


def fit(value, schema, where="the answer"):
    """The same value, or ValueError with what does not have this form. Not every service keeps to a schema."""
    if problems := [*itertools.islice(_misfits(value, schema, where), 20)]:
        raise ValueError("; ".join(problems))
    return value


def _misfits(value, schema, where):
    kind = schema["type"]
    if not isinstance(value, KINDS[kind]) or isinstance(value, bool) != (kind == "boolean"):
        yield f"{where} must be of the type {kind} and not {json.dumps(value)[:100]}"
    elif value not in schema.get("enum", [value]):
        yield f"{where} must be one of {', '.join(schema['enum'])}"
    elif kind == "array":
        for number, item in enumerate(value, 1):
            name = next((item[part] for part in ("url", "id", "file") if isinstance(item.get(part), str)), "") if isinstance(item, dict) else ""
            yield from _misfits(item, schema["items"], f"{where}, number {number}" + (f" ({name[:200]})" if name else ""))  # nobody finds number 17 of a long list
    elif kind == "object" and "properties" in schema:
        yield from (f"{where} needs the part {name}" for name in schema["required"] if name not in value)
        for name, item in value.items():
            if name in schema["properties"]:
                yield from _misfits(item, schema["properties"][name], f"{name} of {where}")
            else:
                yield f"{where} has a part that it must not have: {name[:50]}"

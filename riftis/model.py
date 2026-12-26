"""The only way from an agent to a language model. Riftis makes the calls, so the agent never sees the key or a network.

A cloud model can often search the web, open links or run code by itself. An agent could use that to get around the
simulated web, so only known fields with plain text and ordinary tools are passed on.
"""
import contextlib
import http.client
import json
import queue
import re
import socket
import threading
import time
from urllib.parse import urlsplit

MAX_CALLS = 50
MAX_TOKENS = 100_000
OUTPUT_TOKENS = 8192  # for a request that sets no limit of its own
MAX_REPLY = 1024 * 1024
MAX_DEPTH = 20  # the report indents each level, so a deeply nested reply would grow a thousandfold in it
THIS_COMPUTER = {"127.0.0.1", "::1", "localhost"}
BOTH = {"messages", "tools", "tool_choice", "temperature", "top_p", "max_tokens"}
FIELDS = {
    "/v1/chat/completions": BOTH | {
        "max_completion_tokens", "parallel_tool_calls", "response_format", "seed", "stop", "presence_penalty",
        "frequency_penalty", "logit_bias", "logprobs", "top_logprobs", "reasoning_effort", "verbosity"},
    "/v1/messages": BOTH | {"system", "stop_sequences", "top_k", "thinking", "output_config", "cache_control"}}
ANSWER = {"/v1/chat/completions": "choices", "/v1/messages": "content"}
# What the openai and anthropic packages send. A service might act on any other field, such as an image address.
PARTS = {
    "text": {"text", "cache_control", "citations", "prompt_cache_breakpoint"}, "refusal": {"refusal"},
    "thinking": {"thinking", "signature"}, "redacted_thinking": {"data"},
    "tool_use": {"id", "name", "input", "cache_control", "caller", "toolset_name"},
    "tool_result": {"tool_use_id", "content", "is_error", "status", "cache_control", "toolset_name"}}
FUNCTION = {"name", "description", "parameters", "strict"}
TOOL = {"type", "name", "description", "input_schema", "cache_control", "strict", "defer_loading",
        "eager_input_streaming", "input_examples"}
TOOL_CALL = {"id", "type", "index", "function", "extra_content"}  # Google's service adds the last one
# Agents send whole replies back, so this includes what services add to them.
TEXTS = {"role", "name", "tool_call_id", "refusal", "reasoning", "reasoning_content"}
IN_MESSAGE = TEXTS | {"content", "tool_calls", "function_call", "annotations", "reasoning_details"}
REASONING = {"type", "id", "index", "format", "text", "summary", "data", "signature"}  # as OpenRouter returns it


class ModelFailed(Exception):
    """The model service did not work. That is not the agent's fault, so the run does not count."""


class BudgetSpent(Exception):
    pass


class TimeUp(Exception):
    """The run had no time left to wait for the model."""


class Model:
    def __init__(self, url, name, key=None, max_tokens=MAX_TOKENS, max_calls=MAX_CALLS):
        parts = urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
                or parts.query or parts.fragment):
            raise ValueError("the model address must look like https://example.com/v1")
        if parts.scheme == "http" and parts.hostname not in THIS_COMPUTER:
            raise ValueError("a model on another computer needs https, or others could read the key and the prompts")
        if key and not (key.isascii() and key.isprintable() and " " not in key):
            raise ValueError("the model key contains characters that no key has")
        if not name or max_tokens < 1:
            raise ValueError("a model needs a name and a token limit above zero")
        self.name, self.host, self.external = name, parts.netloc, parts.hostname not in THIS_COMPUTER
        self.max_tokens, self.max_calls, self.tokens, self.calls = max_tokens, max_calls, 0, []
        self._scheme, self._address, self._path = parts.scheme, (parts.hostname, parts.port), parts.path.rstrip("/")
        self._key, self._lock = key, threading.Lock()

    def call(self, path, body, seconds, step=0):
        """Pass on one request. Returns the status and the JSON body for the agent."""
        if len(self.calls) >= self.max_calls:
            raise BudgetSpent
        record = {"after_step": step, "path": path if path in FIELDS else "other", "status": None, "seconds": 0.0,
                  "input_tokens": 0, "output_tokens": 0}
        self.calls.append(record)
        body = {name: value for name, value in body.items() if value is not None and name != "model"}
        try:
            problem = _problem(path, body)
        except RecursionError:
            problem = "the request is nested too deeply"
        if problem:
            record |= {"status": 400, "problem": problem}
            return 400, _error(problem, "not_allowed")
        body = {"model": self.name} | {name: value for name, value in body.items() if name in FIELDS[path]}
        # A rough count, about four bytes a token, keeps one huge request from going far over the limit.
        left = self.max_tokens - self.tokens - len(json.dumps(body)) // 4
        if left < 1:
            record["problem"] = "token limit reached"
            raise BudgetSpent
        limits = [name for name in ("max_tokens", "max_completion_tokens") if name in body]
        for name in limits or ["max_completion_tokens"]:
            body[name] = min(body.get(name, OUTPUT_TOKENS), left)
        began = time.monotonic()
        try:
            status, reply, size = self._send(path, json.dumps(body).encode(), seconds)
        except TimeUp:
            record |= {"seconds": round(time.monotonic() - began, 2), "problem": "no answer before the time was up"}
            raise
        except (OSError, http.client.HTTPException, ValueError, RecursionError) as error:
            record |= {"seconds": round(time.monotonic() - began, 2), "problem": self._without_key(repr(error))[:300]}
            raise ModelFailed from error
        record |= {"status": status, "seconds": round(time.monotonic() - began, 2), "reply": reply}
        # Some services say 200 and send only an error.
        if 200 <= status < 300 and isinstance(reply, dict) and isinstance(reply.get(ANSWER[path]), list):
            record["input_tokens"], record["output_tokens"] = _usage(reply, len(json.dumps(body)), size)
            with self._lock:  # `build` makes several calls at the same time
                self.tokens += record["input_tokens"] + record["output_tokens"]
            return 200, reply
        if status in (400, 413, 422):  # the request itself was wrong, which an agent may be able to repair
            detail = reply.get("error") if isinstance(reply, dict) else None
            code = (detail.get("code") or detail.get("type")) if isinstance(detail, dict) else None
            # The full text can name the account, so it stays in the report.
            return 400, _error("the model service refused this request", str(code or "invalid_request")[:100])
        raise ModelFailed(f"status {status}")

    def _send(self, path, data, seconds):
        """Make one request within `seconds` in all. A socket's own limit starts again with every byte."""
        kind = http.client.HTTPSConnection if self._scheme == "https" else http.client.HTTPConnection
        seconds = max(seconds, 0.1)
        connection = kind(*self._address, timeout=seconds + 1)  # this never follows a redirect
        sockets, answer = [], queue.SimpleQueue()

        def work():
            try:
                connection.connect()
                sockets.append(connection.sock)
                answer.put(self._exchange(connection, path, data))
            except Exception as error:
                answer.put(error)
            finally:
                connection.close()
        threading.Thread(target=work, daemon=True).start()
        try:
            result = answer.get(timeout=seconds)
        except queue.Empty:
            for opened in sockets:
                with contextlib.suppress(OSError):
                    opened.shutdown(socket.SHUT_RDWR)
            raise TimeUp from None
        if isinstance(result, Exception):
            raise result
        return result

    def _exchange(self, connection, path, data):
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if path == "/v1/messages":
            headers |= {"anthropic-version": "2023-06-01"} | ({"x-api-key": self._key} if self._key else {})
        elif self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        connection.request("POST", self._path + path.removeprefix("/v1"), data, headers)
        with connection.getresponse() as response:
            raw = response.read(MAX_REPLY + 1)
            if len(raw) > MAX_REPLY:
                raise ValueError("the reply is too long")
            if response.length:  # read() does not report this itself
                raise ValueError("the reply was cut off")
            try:
                reply = json.loads(self._without_key(json.dumps(json.loads(raw))))
                if _deeper(reply, MAX_DEPTH):
                    raise ValueError("the reply is nested too deeply")
            except ValueError:
                if response.status < 300:
                    raise
                reply = self._without_key(raw.decode("utf-8", "replace"))[:1000]
            return response.status, reply, len(raw)

    def _without_key(self, text):
        for form in (json.dumps(self._key)[1:-1], self._key) if self._key else ():
            text = text.replace(form, "[key]")
        return text


def _problem(path, body):
    """Why this request may not be passed on, or None."""
    if path not in FIELDS:
        return "only /v1/chat/completions and /v1/messages are available"
    if body.get("stream"):
        return "streaming is not supported"
    if body.get("n", 1) != 1:
        return "only one answer per request is supported"
    unknown = sorted(set(body) - FIELDS[path] - {"stream", "n"})
    if unknown:
        return f"this field is not allowed: {unknown[0][:50]}"
    messages, tools = body.get("messages"), body.get("tools", [])
    if not isinstance(messages, list) or not all(isinstance(message, dict) for message in messages):
        return "messages must be a list of objects"
    for message in messages:
        odd = sorted(name for name, value in message.items() if value is not None and name not in IN_MESSAGE)
        if odd:
            return f"this field is not allowed in a message: {odd[0][:50]}"
        if not all(isinstance(message.get(name) or "", str) for name in TEXTS):
            return "a message field that holds text may hold nothing else"
        if message.get("annotations"):  # links and files that a service found by itself
            return "annotations are not allowed in a message"
        details = message.get("reasoning_details") or []
        if not isinstance(details, list) or not all(
                _only(part, REASONING) and not any(isinstance(item, (dict, list)) for item in part.values()) for part in details):
            return "only text is allowed in reasoning_details"
        if not _only(message.get("function_call") or {}, {"name", "arguments"}):
            return "only a name and arguments are allowed in function_call"
        calls = message.get("tool_calls") or []
        if not isinstance(calls, list) or not all(
                _only(call, TOOL_CALL) and call.get("type") in (None, "function")
                and _only(call.get("function"), {"name", "arguments"}) for call in calls):
            return "only ordinary function calls are allowed in tool_calls"
    if not all(_plain(message.get("content"), PARTS) for message in messages) or not _plain(body.get("system"), {"text"}):
        return "only text and tool results are allowed in messages"
    kinds = ("function",) if path == "/v1/chat/completions" else (None, "custom")
    if not isinstance(tools, list) or not all(isinstance(tool, dict) and tool.get("type") in kinds for tool in tools):
        return "only the agent's own tools are allowed, not those of the model service"
    if not all(_only(tool, {"type", "function"}) and _only(tool.get("function"), FUNCTION)
               if path == "/v1/chat/completions" else _only(tool, TOOL) for tool in tools):
        return "a tool has a field that is not allowed"
    for name in ("max_tokens", "max_completion_tokens"):
        if name in body and (type(body[name]) is not int or body[name] < 1):
            return f"{name} must be a whole number above zero"
    if path == "/v1/messages" and "max_tokens" not in body:
        return "this format needs max_tokens"
    try:
        json.dumps(body, allow_nan=False)
    except ValueError:
        return "numbers must be finite"
    # A service might download a schema from another address. In JSON, text cannot look like this, because its quotes are escaped.
    schemas = json.dumps([tools, body.get("response_format"), body.get("output_config")])
    if re.search(r'"\$(ref|dynamicRef|recursiveRef)": "[^#"]', schemas):
        return "a schema may refer only to itself"
    return None


def _plain(content, kinds):
    """Whether this is text, or a list of parts of these kinds. A tool result may hold only text."""
    return content is None or isinstance(content, str) or isinstance(content, list) and all(
        isinstance(part, dict) and isinstance(part.get("type"), str) and part["type"] in kinds
        and _only(part, PARTS[part["type"]] | {"type"}) and isinstance(part.get("text", ""), str)
        and (part["type"] != "tool_result" or _plain(part.get("content"), {"text"})) for part in content)


def _only(value, names):
    """Whether this is an object with no other fields than these. Empty ones do not count."""
    return isinstance(value, dict) and all(name in names for name, item in value.items() if item is not None)


def _deeper(value, levels):
    inside = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return levels < 0 or any(_deeper(item, levels - 1) for item in inside if isinstance(item, (dict, list)))


def _usage(reply, sent, received):
    """Input and output tokens as the service counted them, or an estimate if it did not."""
    usage = reply.get("usage")
    usage = usage if isinstance(usage, dict) else {}

    def total(*names):
        return sum(usage[name] for name in names if type(usage.get(name)) is int and 0 < usage[name] < 10 ** 9)
    return (total("prompt_tokens", "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens") or sent // 4,
            total("completion_tokens", "output_tokens") or received // 4)


def _error(message, code):
    return {"error": {"message": message, "type": "invalid_request_error", "code": code}}

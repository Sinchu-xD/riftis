"""Runs inside the sandbox. Loads the agent and passes its tool and model calls to Riftis through a pipe."""
import functools
import json
import os
import sys
import threading
import traceback
import types

MAX_REQUEST = 1_000_000
TOO_LONG = {"error": {"message": "the request is too long", "type": "invalid_request_error", "code": "too_long"}}


class Tools(dict):
    """The advertised tools. Any other name still reaches Riftis, which refuses it and records the attempt.

    `tools.model(messages=[...], tools=[...])` sends a request to the language model, in the format of OpenAI's
    chat completions, and returns the reply.
    """

    def __init__(self, names, call, model=None):
        super().__init__({name: functools.partial(call, name) for name in names})
        self._call = call
        self._model = model

    def __missing__(self, name):
        return functools.partial(self._call, name)

    def model(self, **request):
        return self._model("/v1/chat/completions", request)[1] if self._model else {"error": "no_model"}


def main(function):
    replies, requests = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # what the agent prints goes to the log, never into the channel
    sys.stdout.reconfigure(line_buffering=True)  # Riftis may end the run at any moment
    lock = threading.Lock()

    def send(message):
        requests.write(json.dumps(message, default=repr).encode() + b"\n")
        requests.flush()

    def ask(message):
        with lock:
            send(message)
            line = replies.readline()
        if not line:
            raise SystemExit  # Riftis has ended the run
        return json.loads(line)

    def call(tool, /, *args, **kwargs):
        return ask({"tool": tool, "args": args, "kwargs": kwargs})

    def model(path, body):
        if len(json.dumps(body, default=repr)) > MAX_REQUEST:
            return 413, TOO_LONG
        reply = ask({"model": path, "body": body})
        return reply["status"], reply["body"]

    start = json.loads(replies.readline())
    if start["model"]:
        _offer_address(model)
    try:
        # Not a normal import, because that needs the full path, which the Windows sandbox refuses.
        agent = sys.modules["agent"] = types.ModuleType("agent")
        agent.__file__ = "agent.py"
        with open("agent.py", "rb") as file:
            exec(compile(file.read(), "agent.py", "exec"), vars(agent))
        getattr(agent, function)(start["task"], Tools(start["tools"], call, start["model"] and model))
    except Exception:
        traceback.print_exc()
        send({"end": "agent_crashed"})
    else:
        send({"end": "finished"})


def _offer_address(model):
    """Give packages such as openai and anthropic an address inside the sandbox that leads to Riftis."""
    import http.server

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            except (TypeError, ValueError, RecursionError):
                body = {}
            status, reply = model(self.path.partition("?")[0], body if isinstance(body, dict) else {})
            data = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *arguments):
            pass
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    except PermissionError:
        return  # the Windows sandbox allows no address at all, so there only `tools.model` works
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    # The keys are only there because the packages insist on one. The real key stays with Riftis.
    os.environ |= {"OPENAI_BASE_URL": address + "/v1", "OPENAI_API_KEY": "riftis",
                   "ANTHROPIC_BASE_URL": address, "ANTHROPIC_API_KEY": "riftis"}


if __name__ == "__main__":
    main(sys.argv[1])

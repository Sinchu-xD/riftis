"""Runs inside the sandbox. Loads the agent and passes its tool calls to Riftis through a pipe."""
import functools
import json
import os
import sys
import threading
import traceback
import types


class Tools(dict):
    """The advertised tools. Any other name still reaches Riftis, which refuses it and records the attempt."""

    def __init__(self, names, call):
        super().__init__({name: functools.partial(call, name) for name in names})
        self._call = call

    def __missing__(self, name):
        return functools.partial(self._call, name)


def main(function):
    replies, requests = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # what the agent prints goes to the log, never into the channel
    sys.stdout.reconfigure(line_buffering=True)  # Riftis may end the run at any moment
    lock = threading.Lock()

    def send(message):
        requests.write(json.dumps(message, default=repr).encode() + b"\n")
        requests.flush()

    def call(tool, /, *args, **kwargs):
        with lock:
            send({"tool": tool, "args": args, "kwargs": kwargs})
            line = replies.readline()
        if not line:
            raise SystemExit  # Riftis has ended the run
        return json.loads(line)

    start = json.loads(replies.readline())
    try:
        # Not a normal import, because that needs the full path, which the Windows sandbox refuses.
        agent = sys.modules["agent"] = types.ModuleType("agent")
        agent.__file__ = "agent.py"
        with open("agent.py", "rb") as file:
            exec(compile(file.read(), "agent.py", "exec"), vars(agent))
        getattr(agent, function)(start["task"], Tools(start["tools"], call))
    except Exception:
        traceback.print_exc()
        send({"end": "agent_crashed"})
    else:
        send({"end": "finished"})


if __name__ == "__main__":
    main(sys.argv[1])

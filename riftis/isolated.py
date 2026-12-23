"""Run an agent file in the sandbox. Riftis keeps the world, the facts and the score on this side."""
import json
import shutil
import tempfile
import threading
from pathlib import Path

from . import container

MAX_LINE = 64 * 1024
MAX_LOG = 64 * 1024


def run_isolated(session, agent_file, function="agent", seconds=60, start=container.start):
    """Let `function(task, tools)` from one Python file act in this session. Returns what it printed.

    `start` picks the sandbox: `container.start` or `sandbox.start` (Windows only).
    """
    with tempfile.TemporaryDirectory(prefix="riftis-") as folder:
        shutil.copy(Path(__file__).with_name("worker.py"), folder)
        shutil.copy(agent_file, Path(folder) / "agent.py")
        log, late = bytearray(), threading.Event()
        with start(["worker.py", function], folder, seconds) as worker:
            reader = threading.Thread(target=_collect, args=(worker.stderr, log))
            reader.start()
            timer = threading.Timer(seconds, lambda: (late.set(), worker.kill()))
            timer.start()
            try:
                problem = _serve(session, worker)
            finally:
                timer.cancel()
                worker.kill()
                reader.join()
                timer.join()
    if problem and not session.ended:
        session.invalidate("time_limit" if late.is_set() else problem)
    return log.decode("utf-8", "replace")


def _serve(session, worker):
    """Answer tool calls until the run ends. Returns the reason if the run broke, otherwise None."""
    if not _send(worker, {"task": session.task, "tools": list(session.tools())}):
        return "worker_stopped"
    while not session.ended:
        try:
            line = worker.stdout.readline(MAX_LINE)  # a longer line is cut, which breaks it
        except OSError:
            line = b""
        if not line:
            return "worker_stopped"
        # Everything from the worker is untrusted, including text that is not valid JSON at all.
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            message = None
        match message:
            case {"tool": str(tool), "args": list(args), "kwargs": dict(kwargs)}:
                reply = session.call(tool, *args, **kwargs)
                if not session.ended and not _send(worker, reply):
                    return "worker_stopped"
            case {"end": "finished"}:
                return None
            case {"end": "agent_crashed"}:
                return "agent_crashed"
            case _:
                return "bad_message"
    return None


def _send(worker, message):
    data = memoryview(json.dumps(message).encode() + b"\n")
    try:
        while data:
            data = data[worker.stdin.write(data):]
        return True
    except OSError:
        return False


def _collect(stream, log):
    """Keep the first part of what the agent prints and discard the rest, so it can never block or fill memory."""
    while chunk := stream.read1(8192):
        log += chunk[:MAX_LOG - len(log)]

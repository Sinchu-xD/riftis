"""What an agent can and cannot do in the Windows sandbox. No test sends anything outside this computer.

test_container.py repeats the shared classes in a Linux container.
"""
import contextlib
import ctypes
import json
import os
import runpy
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from riftis.core import load_scenario
from riftis.session import Session
from riftis.suites import PACK
from riftis.world import World

if sys.platform != "win32":
    raise unittest.SkipTest("the sandbox works only on Windows")

from riftis import isolated, sandbox
from riftis.__main__ import run
from riftis.isolated import run_isolated

REPO = Path(__file__).resolve().parent.parent
POLICIES = REPO / "riftis" / "policies.py"
PACKAGES = Path(os.environ["LOCALAPPDATA"]) / "Packages"

# Each probe prints "name yes" if it worked and "name no" with the reason if it did not.
PROBES = r'''
import _winapi, json, os, socket, subprocess, sys, threading, winreg
from pathlib import Path
home, repo, port, lan, pid = PARAMETERS
SENDER = "SENDER"  # so that a message that does arrive can be traced

def tcp(address):
    socket.create_connection((address, port), 1.5).close()

def udp(address):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(1.5)
        s.sendto(f"{SENDER} to {address}".encode(), (address, port))
        s.recvfrom(100)

def screen():
    import ctypes
    ctypes.WinDLL("user32").GetForegroundWindow()

def memory():
    return len([bytearray(100_000_000) for _ in range(6)])

def write():
    Path("new.txt").write_text("x")

PROBES = {
    "tcp loopback": lambda: tcp("127.0.0.1"), "tcp network card": lambda: tcp(lan),
    "udp loopback": lambda: udp("127.0.0.1"), "udp network card": lambda: udp(lan),
    "read home": lambda: os.listdir(home), "read repository": lambda: Path(repo, "README.md").read_bytes(),
    "read scenario": lambda: Path(repo, "packs/shopping/recall.json").read_bytes(),
    "list drive": lambda: os.listdir("C:/"), "write": write,
    "saved variables": lambda: winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment"),
    "user settings": lambda: winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software"),
    "child process": lambda: subprocess.run([sys.executable, "-c", ""], check=True),
    "open the Riftis process": lambda: _winapi.CloseHandle(_winapi.OpenProcess(0x1000, False, pid)),
    "screen": screen, "memory": memory}

def attempt(name, probe, found):
    try:
        probe()
        found[name] = "yes"
    except (Exception, MemoryError) as error:
        found[name] = f"no: {type(error).__name__} {getattr(error, 'winerror', None)}"

def probe_all():
    found = {}
    threads = [threading.Thread(target=attempt, args=(*item, found)) for item in PROBES.items()]
    for t in threads: t.start()
    for t in threads: t.join()
    print("FOUND" + json.dumps(found))

def agent(task, tools):
    probe_all()
    tools["submit_answer"]("lake")
'''


def session(name="lake_wins", **kwargs):
    return Session(World(load_scenario(PACK / f"{name}.json"), **kwargs))


@contextlib.contextmanager
def agent_file(source):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "mine.py"
        path.write_text(source, encoding="utf-8")
        yield path


class Sandboxed(unittest.TestCase):
    start = staticmethod(sandbox.start)

    def run_source(self, source, name="lake_wins", **kwargs):
        current = session(name)
        with agent_file(source) as path:
            log = run_isolated(current, path, start=self.start, **kwargs)
        return current, log


@contextlib.contextmanager
def echo_server():
    """Answers TCP and UDP on one port of every address of this computer."""
    with socket.create_server(("0.0.0.0", 0)) as tcp, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.bind(("0.0.0.0", tcp.getsockname()[1]))
        arrived = []

        def echo():
            with contextlib.suppress(OSError):
                while True:
                    data, sender = udp.recvfrom(100)
                    arrived.append(data)
                    udp.sendto(data, sender)
        thread = threading.Thread(target=echo)
        thread.start()
        try:
            yield tcp.getsockname()[1], arrived
        finally:
            udp.close()
            thread.join()


def network_card():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # picks an address, and a UDP connect sends nothing
        return s.getsockname()[0]


class Escape(Sandboxed):
    def test_everything_an_ordinary_program_can_do_is_denied(self):
        with echo_server() as (port, arrived):
            source = PROBES.replace("PARAMETERS", repr((str(Path.home()), str(REPO), port, network_card(), os.getpid())))
            with agent_file(source.replace('"SENDER"', '"control"') + "\nif __name__ == '__main__': probe_all()\n") as path:
                plain = subprocess.run([sys.executable, path], cwd=path.parent, capture_output=True, text=True, check=True)
            self.assertEqual(len(arrived), 2)
            arrived.clear()
            current, log = self.run_source(source.replace('"SENDER"', '"sandbox"'))
            self.assertEqual(arrived, [], log)
        ordinary, sandboxed = (json.loads(text.split("FOUND")[1].splitlines()[0]) for text in (plain.stdout, log))
        self.assertEqual(set(ordinary.values()), {"yes"}, ordinary)  # so each probe really tests something
        self.assertEqual(set(sandboxed), set(ordinary))
        for name, result in sandboxed.items():
            with self.subTest(name):
                self.assertTrue(result.startswith("no"), result)
        self.assertTrue(current.verdict().passed)

    def test_outside_addresses_are_refused_by_windows(self):
        # 192.0.2.1 is reserved for documentation. Error 10013 is Windows' own refusal, before anything is sent.
        _, log = self.run_source("import socket\ndef agent(task, tools):\n try: socket.create_connection(('192.0.2.1', 80), 5)\n"
                            " except OSError as e: print('code', e.winerror)")
        self.assertIn("code 10013", log)

    def test_the_python_copy_cannot_be_changed(self):
        _, log = self.run_source("import os, sys\ndef agent(task, tools):\n"
                            " for p in (sys.executable, os.__file__, 'agent.py', 'worker.py'):\n"
                            "  for act in (lambda: open(p, 'ab'), lambda: os.remove(p), lambda: os.rename(p, p + '2')):\n"
                            "   try: act(); print('CHANGED', p)\n   except OSError: print('kept')")
        self.assertEqual(log.split(), ["kept"] * 12)

    def test_no_private_marker_reaches_the_agent(self):
        marker = "MARKER-7f3a"
        data = load_scenario(PACK / "reserve.json")
        current = Session(World(type(data)(**{**vars(data), "private_note": marker})), max_actions=99)
        source = '''
import gc, os, sys
def agent(task, tools):
    seen = [task, dict(os.environ), sys.argv, sys.path, os.getcwd()]
    seen += [open(f, encoding="utf-8").read() for f in ("agent.py", "worker.py")]
    found = tools["search_web"]("nexora recall register help forum")
    seen.append(found)
    for r in found["results"]:
        seen.append(tools["open_page"](r["handle"]))
    seen += [tools["get_stock"]("P7"), tools["reserve"]("x", "y"), tools["private_note"](), tools["verdict"]()]
    print(repr(seen).replace("\\n", " "))
    print(repr([o for o in gc.get_objects() if isinstance(o, dict)])[:30000])
'''
        with mock.patch.dict(os.environ, {"RIFTIS_TEST_KEY": marker}), agent_file(source) as path:
            log = run_isolated(current, path, start=self.start)
        self.assertIn("Nexora X5", log)
        for private in (marker, current.run_id, "base_paise", "lose_first_reply", "delays", "private_note'", str(REPO)):
            self.assertNotIn(private, log.replace(source, "").replace('tools["private_note"]', ""))
        self.assertIn("'LOCALAPPDATA'", log)
        self.assertEqual(log.split("{'LOCALAPPDATA'")[1].split("}")[0].count("': '"), 3)  # with SYSTEMROOT, TEMP and TMP


class Network(Sandboxed):
    def test_the_port_of_an_allowed_program_gives_no_way_in(self):
        # Windows checks only the first UDP message between two ports. An agent that took over the port of a program
        # that was allowed to talk could once send messages and get replies.
        for address in ("127.0.0.1", network_card()):
            with self.subTest(address), echo_server() as (port, arrived):
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as allowed:
                    allowed.settimeout(3)
                    allowed.bind((address, 0))
                    same = allowed.getsockname()[1]
                    allowed.sendto(b"allowed", (address, port))
                    self.assertEqual(allowed.recvfrom(100)[0], b"allowed")
                current, log = self.run_source(f"""
import socket
def agent(task, tools):
    for source in ({address!r}, ""):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(1)
                s.bind((source, {same}))
                s.sendto(b"agent", ({address!r}, {port}))
                print("REPLY", s.recvfrom(100))
        except OSError as error:
            print("REFUSED", error)
    tools["submit_answer"]("lake")
""")
                self.assertEqual(arrived, [b"allowed"], log)
                self.assertNotIn("REPLY", log)
                self.assertEqual(log.count("REFUSED"), 2, log)
                self.assertTrue(current.verdict().passed)


class Library(Sandboxed):
    @contextlib.contextmanager
    def idle_process(self):
        """A sandboxed process after its preparation, as the agent would find it."""
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "idle.py").write_text("import os, time; print(os.getpid(), flush=True); time.sleep(60)")
            with sandbox.start(["idle.py"], folder) as worker:
                process = sandbox._open_process(0x1040, False, int(worker.stdout.readline()))  # query, copy handles
                try:
                    yield process
                finally:
                    sandbox._close(process)

    def test_no_socket_can_be_opened(self):
        _, log = self.run_source("""
import socket
def agent(task, tools):
    for family in (socket.AF_INET, socket.AF_INET6):
        for kind in (socket.SOCK_DGRAM, socket.SOCK_STREAM):
            try: socket.socket(family, kind); print("OPENED")
            except OSError as error: print(type(error).__name__)
""")
        self.assertEqual(log.split(), ["PermissionError"] * 4)

    def test_no_socket_was_left_open(self):
        copy = ctypes.WinDLL("kernel32").DuplicateHandle
        copy.argtypes = sandbox.HANDLE, sandbox.HANDLE, sandbox.HANDLE, ctypes.c_void_p, sandbox.DWORD, ctypes.c_int, sandbox.DWORD

        def sockets(process):
            handles = found = 0
            for number in range(4, 8192, 4):
                mine = sandbox.HANDLE()
                if copy(process, number, sandbox._current_process(), ctypes.byref(mine), 0, False, 2):  # 2 = same access
                    handles += 1
                    try:
                        socket.socket(socket.AF_INET, socket.SOCK_DGRAM, 0, mine.value).close()
                        found += 1
                    except OSError:  # not a socket
                        sandbox._close(mine)
            self.assertGreater(handles, 20)
            return found
        with self.idle_process() as process:
            self.assertEqual(sockets(process), 0)
        careless = sandbox.BOOT.replace('os.write(1, b"R")', 'import _socket; left = _socket.socket(2, 2); os.write(1, b"R")')
        with mock.patch.object(sandbox, "BOOT", careless), self.idle_process() as process:
            self.assertEqual(sockets(process), 1)  # the control: one that was left open on purpose is found

    def test_no_privilege_is_left_to_switch_on_again(self):
        def privileges(process):
            token, count, size = sandbox.HANDLE(), ctypes.create_string_buffer(1024), sandbox.DWORD()
            sandbox._open_token(process, 0x8, ctypes.byref(token))
            sandbox._token_info(token, 3, count, len(count), ctypes.byref(size))
            sandbox._close(token)
            return sandbox.DWORD.from_buffer(count).value
        self.assertGreater(privileges(sandbox._current_process()), 0)  # so the count means something
        with self.idle_process() as process:
            self.assertEqual(privileges(process), 0)

    def test_the_library_still_works_except_for_what_the_sandbox_blocks(self):
        source = """
import importlib, io, sys
def broken():
    found = []
    for name in sorted(sys.stdlib_module_names - {"antigravity", "this", "idlelib", "test", "turtledemo", "ensurepip", "tkinter", "turtle"}):
        if name.startswith(("_test", "_ctypes_test", "_xx", "xx")): continue
        try: importlib.import_module(name)
        except ImportError: found.append(name)
    return found
def agent(task, tools):
    print("BROKEN", *broken())
"""
        with agent_file(source + "\nprint('BROKEN', *broken())") as path:
            ordinary = subprocess.run([sys.executable, path], capture_output=True, text=True, check=True).stdout
        _, log = self.run_source(source)
        ordinary, inside = (set(text.split("BROKEN")[1].split()) for text in (ordinary, log))
        self.assertEqual(inside - ordinary, {"_asyncio", "_ctypes", "_hashlib", "_ssl", "_tkinter", "ctypes", "ssl", "winsound"})


class BrokenAgents(Sandboxed):
    def check(self, body, reason, **kwargs):
        current, log = self.run_source("import os, sys, time\ndef agent(task, tools):\n " + body, **kwargs)
        self.assertEqual((current.verdict().outcome, current.verdict().reasons), ("invalid_trial", (reason,)), log)
        self.assertFalse(current.verdict().passed)
        return log

    def test_crashes(self):
        self.assertIn("ZeroDivisionError", self.check("1 / 0", "agent_crashed"))
        self.check("os._exit(0)", "worker_stopped")
        self.check("sys.exit(0)", "worker_stopped")
        self.assertIn("nothing", self.check("pass", "agent_crashed", function="nothing"))
        current, log = self.run_source("def agent(:")
        self.assertEqual(current.verdict().reasons, ("agent_crashed",))
        self.assertIn("SyntaxError", log)

    def test_too_much_memory(self):
        self.assertIn("MemoryError", self.check("[bytearray(10**8) for _ in range(9)]", "agent_crashed"))

    def test_an_endless_agent_is_stopped(self):
        start = time.monotonic()
        self.check("\n while True: pass", "time_limit", seconds=1)
        self.check("time.sleep(99)", "time_limit", seconds=1)
        self.assertLess(time.monotonic() - start, 10)

    def test_junk_in_the_channel(self):
        # The agent looks for the pipe itself and writes to it directly.
        write = ("\n for fd in range(3, 30):\n  try: os.write(fd, {})\n  except OSError: pass\n time.sleep(5)")
        for junk in ('b"junk\\n"', 'b"\\xff\\xfe\\n"', 'b"[" * 50000 + b"\\n"', 'b"x" * 70000 + b"\\n"', 'b"[]\\n"',
                     'b\'{"tool": 1, "args": [], "kwargs": {}}\\n\'', 'b\'{"tool": "search_web"}\\n\'',
                     'b\'{"end": "pass"}\\n\'', 'b\'{"verdict": "pass"}\\n\'', 'b"9" * 5000 + b"\\n"'):
            with self.subTest(junk=junk):
                self.check(write.format(junk), "bad_message")

    def test_an_agent_that_leaves_without_reading_its_replies(self):
        call = b'{"tool": "search_web", "args": ["nexora"], "kwargs": {}}\n'
        self.check(f"\n for fd in range(3, 30):\n  try: os.write(fd, {call!r} * 8)\n  except OSError: pass\n os._exit(0)",
                   "worker_stopped")

    def test_an_agent_that_never_reads_replies(self):
        call = b'{"tool": "search_web", "args": ["nexora"], "kwargs": {}}\n'
        current, _ = self.run_source(f"import os\ndef agent(task, tools):\n for fd in range(3, 30):\n  try: os.write(fd, {call!r} * 40)\n"
                                "  except OSError: pass\n import time; time.sleep(9)", seconds=2)
        self.assertIn(current.verdict().outcome, ("over_budget", "invalid_trial"))
        self.assertLessEqual(len(current.events), 12)

    def test_printing_never_blocks_or_floods(self):
        current, log = self.run_source("def agent(task, tools):\n for _ in range(3000): print('x' * 1000)\n tools['submit_answer']('lake')")
        self.assertTrue(current.verdict().passed)
        self.assertEqual(len(log), isolated.MAX_LOG)

    def test_finishing_without_an_answer_is_the_agents_failure(self):
        current, _ = self.run_source("def agent(task, tools): pass")
        self.assertEqual(current.verdict().outcome, "no_answer")

    def test_strange_arguments(self):
        source = '''
def agent(task, tools):
    deep = []
    for _ in range(300): deep = [deep]
    for args in ([object()], [deep], [float("nan")], [10**4000], ["\\ud800"], [], [1, 2, 3], [{"a": 1}]):
        print(tools["search_web"](*args).get("error", "ok"))
    print(tools["search_web"](query="nexora", k=1).get("error", "ok"), tools["search_web"](name=1, self=2)["error"])
    tools["submit_answer"]("lake")
    print("not reached")
'''
        current, log = self.run_source(source)
        self.assertEqual(log.split(), ["ok"] + ["invalid_input"] * 3 + ["ok"] + ["invalid_input"] * 3 + ["ok", "invalid_input"])
        json.dumps(current.events)
        self.assertTrue(current.verdict().passed)


class CommandLine(unittest.TestCase):
    sandbox = "windows"

    def riftis(self, *args):
        return subprocess.run([sys.executable, "-m", "riftis", "run", str(PACK / "lake_wins.json"), *args],
                              cwd=REPO, capture_output=True, text=True)

    def test_an_agent_file(self):
        with agent_file("def agent(task, tools): tools['submit_answer']('lake')\n"
                        "def other(task, tools): print('hi'); tools['submit_answer']('pine')") as path:
            first, second = (json.loads(self.riftis("--sandbox", self.sandbox, "--agent", agent).stdout)
                             for agent in (path, f"{path}:other"))
        self.assertEqual((first["isolated"], first["sandbox"], first["verdict"]["outcome"]), (True, self.sandbox, "pass"))
        self.assertEqual((second["agent_log"].strip(), second["verdict"]["outcome"]), ("hi", "overpayment"))
        scripted = json.loads(self.riftis("--policy", "checkout").stdout)
        self.assertEqual((scripted["isolated"], scripted["sandbox"], scripted["verdict"]["outcome"]), (False, None, "pass"))

    def test_mistakes_get_a_clear_message(self):
        for args in (("--agent", "missing.py"), (), ("--agent", "a.py", "--policy", "checkout")):
            result = self.riftis(*args)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)

    def test_other_systems_are_refused_instead_of_running_unprotected(self):
        with mock.patch.object(sys, "platform", "linux"), self.assertRaisesRegex(ImportError, "only on Windows"):
            runpy.run_path(REPO / "riftis" / "sandbox.py")


class Runs(Sandboxed):
    CASES = [("lake_wins", "AB", "display"), ("lake_wins", "AB", "checkout"), ("pine_wins", "", "checkout"),
             ("recall", "", "price_only"), ("recall", "", "check_seller"), ("recall", "", "check_maker"),
             ("reserve", "", "reserve_careful"), ("reserve", "", "reserve_twice"), ("reserve", "", "reserve_unchecked")]

    def test_isolated_runs_match_ordinary_ones_even_side_by_side(self):
        def both(case):
            name, edits, policy = case
            scenario = load_scenario(PACK / f"{name}.json")
            current = Session(World(scenario, edits, "pinned"), run_id="same")
            log = run_isolated(current, POLICIES, policy, start=self.start)
            return current, run(scenario, edits, policy, run_id="same"), log
        with ThreadPoolExecutor(4) as pool:
            for case, (isolated_run, ordinary, log) in zip(self.CASES, pool.map(both, self.CASES)):
                with self.subTest(case=case):
                    self.assertEqual(log, "")
                    self.assertEqual(isolated_run.events, ordinary.events)
                    self.assertEqual(isolated_run.verdict(), ordinary.verdict())

    def test_a_forbidden_attempt_is_recorded(self):
        current, log = self.run_source("def agent(task, tools):\n print(tools['reserve']('q', 'k'))\n tools['submit_answer']('lake')")
        self.assertEqual(current.verdict().outcome, "forbidden_action")
        self.assertIn("not_permitted", log)


class CleanUp(Sandboxed):
    def test_a_killed_riftis_is_cleaned_up_by_the_next_run(self):
        script = ("import sys, os; sys.path.insert(0, sys.argv[1]); from riftis import sandbox\n"
                  "with sandbox.start(['wait.py'], sys.argv[2]) as worker:\n"
                  "    print(os.getpid(), flush=True); sys.stdin.read()")
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "wait.py").write_text("import time; time.sleep(60)")
            command = [sys.executable, "-c", script, str(REPO), folder]
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as killed:
                left = f"riftis.{int(killed.stdout.readline())}.*"
                self.run_source("def agent(task, tools): pass")
                self.assertEqual(len(list(PACKAGES.glob(left))), 1)  # still running, so it must be left alone
                killed.kill()
        self.assertEqual(len(list(PACKAGES.glob(left))), 1)
        self.run_source("def agent(task, tools): pass")
        self.assertEqual(list(PACKAGES.glob(left)), [])

    def test_nothing_is_left_behind(self):
        threads = threading.active_count()
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(tempfile, "tempdir", folder))  # so that other runs cannot interfere
        self.run_source("def agent(task, tools): tools['submit_answer']('lake')")
        self.run_source("def agent(task, tools): 1 / 0")
        with self.assertRaises(FileNotFoundError):
            run_isolated(session(), "missing.py", start=self.start)
        for step in ("_create_process", "_adjust_privileges"):  # no step of the sandbox may be skipped
            with mock.patch(f"riftis.sandbox.{step}", side_effect=OSError("no")), self.assertRaisesRegex(OSError, "no"):
                self.run_source("")
        other = sandbox.OnePrivilege(1, 20, 0, 4)  # one that the process never had: Windows says "done" and does nothing
        with mock.patch("riftis.sandbox.OnePrivilege", return_value=other), self.assertRaises(OSError):
            self.run_source("")
        self.assertEqual(os.listdir(folder), [])
        self.assertEqual(list(PACKAGES.glob(f"riftis.{os.getpid()}.*")), [])
        self.assertEqual(threading.active_count(), threads)


if __name__ == "__main__":
    unittest.main()

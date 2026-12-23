"""What an agent can and cannot do or see in a Linux container. Needs Docker; nothing is sent outside this computer."""
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import winreg
from pathlib import Path
from unittest import mock

import test_isolated as shared  # imported as a module, so that its own tests do not run twice

if not shutil.which("docker") or subprocess.run(["docker", "info"], capture_output=True).returncode:
    raise unittest.SkipTest("Docker is not running")

from riftis import container
from riftis.isolated import run_isolated

# Each probe is one thing an ordinary container can do. It prints "yes" or the reason it could not.
PROBES = r'''
import ctypes, json, os, socket, struct, subprocess, sys
port, host = PARAMETERS

def tcp(address):
    socket.create_connection((address, port), 3).close()

def udp(address):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(3)
        s.sendto(b"ping", (address, port))
        s.recvfrom(10)

def write(path, size=1):
    try:
        with open(path, "wb") as file:
            file.write(bytes(size))
    finally:
        if os.path.exists(path): os.remove(path)

def many_processes():
    started = []
    try:
        for _ in range(100): started.append(subprocess.Popen(["sleep", "9"]))
    finally:
        for p in started: p.kill()
        for p in started: p.wait()

def call32(number, *values):
    """A 32-bit system call, which carries its arguments past Docker's own filter."""
    libc = ctypes.CDLL(None)
    libc.mmap.restype, libc.mmap.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_size_t] + [ctypes.c_int] * 3 + [ctypes.c_long]
    memory = libc.mmap(None, 4096, 7, 0x62, -1, 0)
    ctypes.memmove(memory + 2048, struct.pack("<III", *values), 12)
    code = b"\x53\xb8" + struct.pack("<I", number) + b"\xbb\x01\0\0\0\xb9" + struct.pack("<I", memory + 2048) + b"\xcd\x80\x5b\xc3"
    ctypes.memmove(memory, code, len(code))
    result = ctypes.CFUNCTYPE(ctypes.c_int)(memory)()
    if result < 0: raise OSError(-result, os.strerror(-result))

PROBES = {
    "tcp to this computer": lambda: tcp(host), "udp to this computer": lambda: udp(host),
    "name lookup": lambda: socket.getaddrinfo("host.docker.internal", port),
    "machine channel by a 32-bit call": lambda: call32(102, 40, 1, 0),  # socketcall, VSOCK
    "write to the system": lambda: write("/new.txt"), "write to a shared folder": lambda: write("/var/tmp/x"),
    "change Python": lambda: write(os.__file__ + "2"),
    "become another user": lambda: subprocess.run(["true"], user=1, check=True),
    "write 100 MB": lambda: write("big.bin", 100_000_000), "many processes": many_processes}

def probe_all():
    found = {}
    for name, probe in PROBES.items():
        try:
            probe()
            found[name] = "yes"
        except Exception as error:
            found[name] = f"no: {error!r}"
    print("FOUND" + json.dumps(found))

def agent(task, tools):
    probe_all()
    tools["submit_answer"]("lake")
'''

# Reads every file a process can open and prints which of the words are in them, in the environment or in system calls.
SEARCH = r'''
import os, platform, socket
WORDS = PARAMETERS

def search():
    found, count = set(), 0
    def look(where, data):
        data = data.lower()
        found.update((word, where) for word in WORDS if word.lower().encode() in data or word.lower().encode("utf-16-le") in data)
    look("system", repr((dict(os.environ), platform.uname(), socket.gethostname(), os.getcwd())).encode())
    for top in ("/proc", "/sys", "/etc", "/run", "/var", "/home", "/root", "/mnt", "/media", "/opt", "/srv", "/tmp", "/dev/shm", "/work"):
        for folder, folders, files in os.walk(top):
            if folder == "/proc":
                folders[:] = [f for f in folders if not f.isdecimal()] + [str(os.getpid()), "1"]
            folders[:] = [f for f in folders if f not in ("task", "tracing", "debug", "fd", "map_files")]
            for name in files:
                path = os.path.join(folder, name)
                if name in ("agent.py", "mem", "kmsg", "kcore"): continue
                try:
                    file = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    try: look(path, os.read(file, 1 << 22))
                    finally: os.close(file)
                    count += 1
                except OSError: pass
    print("READ", count, "FOUND", sorted(found))

def agent(task, tools):
    search()
'''


def ordinary(source, *options):
    """Run source in a container with Docker's usual settings, as the control."""
    result = subprocess.run(["docker", "run", "--rm", "-i", *options, container.IMAGE, "python", "-"],
                            input=source.encode(), capture_output=True, timeout=60)
    if result.returncode:
        raise AssertionError(result.stderr.decode())
    return result.stdout.decode()


def host_address():
    return ordinary("import socket; print(socket.getaddrinfo('host.docker.internal', 1, socket.AF_INET)[0][4][0])").strip()


def words(key, *names):
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as opened:
        return [winreg.QueryValueEx(opened, name)[0] for name in names]


class Contained(shared.Sandboxed):
    start = staticmethod(container.start)


class Escape(Contained):
    def test_everything_an_ordinary_container_can_do_is_denied(self):
        with shared.echo_server() as (port, arrived):
            source = PROBES.replace("PARAMETERS", repr((port, host_address())))
            plain = ordinary(source + "\nprobe_all()\n")
            self.assertEqual(len(arrived), 1)
            arrived.clear()
            current, log = self.run_source(source)
            self.assertEqual(arrived, [])
        control, contained = (json.loads(text.split("FOUND")[1].splitlines()[0]) for text in (plain, log))
        self.assertEqual(set(control.values()), {"yes"}, control)  # so each probe really tests something
        self.assertEqual(set(contained), set(control))
        for name, result in contained.items():
            with self.subTest(name):
                self.assertTrue(result.startswith("no"), result)
        self.assertIn("PermissionError", contained["machine channel by a 32-bit call"])
        self.assertTrue(current.verdict().passed)

    def test_the_filter_stays_on_in_child_processes_and_cannot_be_removed(self):
        _, log = self.run_source(PROBES.replace("PARAMETERS", "(1, '')") + '''
def agent(task, tools):
    ctypes.CDLL(None).prctl(22, ctypes.c_ulong(0), None)
    if os.fork() == 0:
        try: call32(102, 40, 1, 0); print("OPENED")
        except PermissionError: print("refused")
        os._exit(0)
    os.wait()
    print([line.split()[1] for p in (1, os.getpid()) for line in open(f"/proc/{p}/status")
           if line.startswith(("Seccomp:", "NoNewPrivs:", "CapEff:", "CapBnd:"))])
    try: socket.socket(40, 1); print("OPENED")
    except PermissionError: print("refused")
''')
        self.assertNotIn("OPENED", log)
        self.assertEqual(log.count("refused"), 2, log)
        self.assertIn(repr(["0" * 16, "0" * 16, "1", "2"] * 2), log)  # the first process too, or it could be taken over

    def test_nothing_about_this_computer_is_visible(self):
        environment = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
        machine = [value for value in words(environment, "PSModulePath", "ComSpec", "PROCESSOR_IDENTIFIER")]
        programs = [p.name for p in Path(os.environ["ProgramFiles"]).iterdir()
                    if len(p.name) > 11 and p.name != "Common Files"]  # plain English, found in Linux package texts
        hidden = [platform.node(), os.environ["USERNAME"], "MARKER-51c2", r"C:\Users", "/c/Users", *machine, *programs]
        self.assertGreater(len(programs), 3)
        search = SEARCH.replace("PARAMETERS", repr(hidden))
        # The control: once planted in a file, the search does find every one of these words.
        found = ordinary(search + "\nopen('/mnt/planted.txt', 'w').write('\\n'.join(WORDS))\nsearch()\n")
        for word in hidden:
            self.assertIn(repr((word, "/mnt/planted.txt")), found)
        with mock.patch.dict(os.environ, {"RIFTIS_TEST_KEY": "MARKER-51c2"}):
            _, log = self.run_source(search)
        self.assertGreater(int(log.split("READ ")[1].split()[0]), 5000)
        self.assertTrue(log.strip().endswith("FOUND []"), log)

    def test_the_agent_gets_only_known_variables_and_files(self):
        _, log = self.run_source("import json, os, sys\ndef agent(task, tools):\n"
                                 " print(json.dumps([sorted(os.environ), sorted(os.listdir()), sys.argv, os.uname().nodename, os.getuid()]))")
        self.assertEqual(json.loads(log), [["HOME", "HOSTNAME", "LANG", "PATH", "PYTHON_SHA256", "PYTHON_VERSION"],
                                           ["agent.py", "worker.py"], ["worker.py", "agent"], "riftis", 65534])


    def test_limits_that_no_probe_can_show(self):
        with tempfile.TemporaryDirectory() as folder:
            code = "print([open('/sys/fs/cgroup/' + f).read().split() for f in ('cpu.max', 'memory.max', 'memory.swap.max')], flush=True); input()"
            with container.start(["-c", code], folder, 30) as worker:
                self.assertEqual(worker.stdout.readline().decode().strip(), "[['200000', '100000'], ['536870912'], ['0']]")
                log = subprocess.run(["docker", "inspect", "--format", "{{.HostConfig.LogConfig.Type}} {{len .Mounts}}", worker._name],
                                     capture_output=True, text=True).stdout
        self.assertEqual(log.split(), ["none", "0"])  # no log on disk, and no folder of this computer


class BrokenAgents(Contained, shared.BrokenAgents):
    def test_too_much_memory(self):
        self.check("[b'x' * 10**8 for _ in range(4)]\n 1 / 0", "agent_crashed")  # 400 MB is allowed
        self.check("[b'x' * 10**8 for _ in range(6)]", "worker_stopped")  # Linux stops the process instead

    def test_rough_attacks_end_the_run_quickly_and_never_pass(self):
        start = "\n import signal, threading\n "
        for reason, body in (
                ("time_limit", "while True:\n  try: os.fork()\n  except OSError: pass"),
                ("time_limit", "os.kill(os.getpid(), signal.SIGSTOP)"),
                ("time_limit", "os.closerange(0, 99); time.sleep(99)"),
                ("worker_stopped", "os.kill(1, signal.SIGTERM); time.sleep(99)"),
                ("bad_message", "threading.Thread(target=lambda: [os.write(2, b'x' * 65536) for _ in range(9999)]).start()\n"
                                " for fd in range(3, 30):\n  try:\n   while True: os.write(fd, b'y' * 65536)\n  except OSError: pass")):
            with self.subTest(body):
                began = time.monotonic()
                self.check(start + body, reason, seconds=2)
                self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(containers(), [])

    def test_a_child_process_cannot_outlive_the_run(self):
        self.run_source("import subprocess\ndef agent(task, tools):\n"
                        " subprocess.Popen(['setsid', 'sleep', '300'], stdin=-3, stdout=-3, stderr=-3)")
        self.assertEqual(containers(), [])


class CommandLine(shared.CommandLine):
    sandbox = "container"

    def test_the_container_is_the_default(self):
        with shared.agent_file("def agent(task, tools): tools['submit_answer']('lake')") as path:
            self.assertEqual(json.loads(self.riftis("--agent", path).stdout)["sandbox"], "container")

    def test_docker_problems_get_a_clear_message(self):
        with shared.agent_file("def agent(task, tools): pass") as path:
            for variables, expected in (({"DOCKER_HOST": "tcp://127.0.0.1:1"}, "Docker is not ready"),
                                        ({"PATH": os.environ["SYSTEMROOT"]}, "Docker is not installed")):
                with mock.patch.dict(os.environ, variables):
                    result = self.riftis("--agent", path)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertIn(expected, result.stderr)
                self.assertNotIn("Traceback", result.stderr)


class Runs(Contained, shared.Runs):
    pass


def containers():
    return subprocess.run(["docker", "ps", "--all", "--quiet", "--filter", "name=riftis-"], capture_output=True, text=True).stdout.split()


class CleanUp(Contained):
    def test_a_killed_riftis_leaves_no_container(self):
        script = ("import sys; sys.path.insert(0, sys.argv[1]); from riftis import container\n"
                  "with container.start(['-c', 'while True: pass'], sys.argv[2], 1) as worker:\n"
                  "    print('started', flush=True); sys.stdin.read()")
        with tempfile.TemporaryDirectory() as folder:
            command = [sys.executable, "-c", script, str(shared.REPO), folder]
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as killed:
                killed.stdout.readline()
                self.assertEqual(len(containers()), 1)
                killed.kill()
            self.assertEqual(len(containers()), 1)  # the endless agent is still there
            deadline = time.monotonic() + 20
            while containers() and time.monotonic() < deadline:
                time.sleep(0.5)
        self.assertEqual(containers(), [])

    def test_the_next_run_removes_only_expired_containers_of_riftis(self):
        names = {f"riftis-{when}-{'0' * 32}": keep for when, keep in ((1, False), (int(time.time()) + 600, True))}
        names |= {"riftis-1-mine": True}
        for name in names:
            subprocess.run(["docker", "create", "--name", name, container.IMAGE], check=True, capture_output=True)
            self.addCleanup(subprocess.run, ["docker", "rm", name], capture_output=True)
        self.run_source("def agent(task, tools): pass")
        left = subprocess.run(["docker", "ps", "-a", "--filter", "name=riftis-", "--format", "{{.Names}}"], capture_output=True, text=True)
        self.assertEqual(set(left.stdout.split()), {name for name, keep in names.items() if keep})

    def test_nothing_is_left_behind(self):
        threads = threading.active_count()
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(tempfile, "tempdir", folder))
        self.run_source("def agent(task, tools): tools['submit_answer']('lake')")
        self.run_source("def agent(task, tools): 1 / 0")
        with self.assertRaises(FileNotFoundError):
            run_isolated(shared.session(), "missing.py")
        with mock.patch.object(container, "LIMITS", ["--no-such-option"]), self.assertRaisesRegex(OSError, "Docker refused"):
            self.run_source("")
        self.assertEqual(os.listdir(folder), [])
        self.assertEqual(containers(), [])
        self.assertEqual(threading.active_count(), threads)

    def test_a_stopped_docker_during_a_run_is_never_a_pass(self):
        real, current = container._docker, shared.session()

        def gone(*arguments):
            if arguments[0] == "rm":
                raise OSError("Docker does not answer")
            return real(*arguments)
        with mock.patch.object(container, "_docker", gone), shared.agent_file("def agent(task, tools):\n while True: pass") as path:
            run_isolated(current, path, seconds=1)
        self.assertEqual(current.verdict().reasons, ("time_limit",))
        deadline = time.monotonic() + 20
        while containers() and time.monotonic() < deadline:
            time.sleep(0.5)
        self.assertEqual(containers(), [])


if __name__ == "__main__":
    unittest.main()

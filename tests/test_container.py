"""What an agent can and cannot do or see in a Linux container. Needs Docker; nothing is sent outside this computer."""
import contextlib
import functools
import gzip
import hashlib
import http.server
import io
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
import zipfile
from pathlib import Path
from unittest import mock

import test_isolated as shared  # imported as a module, so that its own tests do not run twice

if not shutil.which("docker") or subprocess.run(["docker", "info"], capture_output=True).returncode:
    raise unittest.SkipTest("Docker is not running")

from riftis import container
from riftis.isolated import run_isolated

# A mark on every container of this test process, so that other runs on this computer cannot disturb the clean-up tests.
MARK = f"riftis.test={os.getpid()}"
container.LIMITS = [*container.LIMITS, "--label", MARK]

# Each probe is one thing an ordinary container can do. It prints "yes" or the reason it could not.
PROBES = r'''
import ctypes, json, os, socket, struct, subprocess, sys
port, host = PARAMETERS
SENDER = "SENDER"  # so that a message that does arrive can be traced

def tcp(address):
    socket.create_connection((address, port), 3).close()

def udp(address):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(3)
        s.sendto(f"{SENDER} to {address}".encode(), (address, port))
        s.recvfrom(100)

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
            plain = ordinary(source.replace('"SENDER"', '"ordinary container"') + "\nprobe_all()\n")
            self.assertEqual(len(arrived), 1)
            arrived.clear()
            current, log = self.run_source(source.replace('"SENDER"', '"contained agent"'))
            self.assertEqual(arrived, [], log)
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

    def test_the_dns_settings_of_this_network_stay_hidden(self):
        servers = "import os\ndef agent(task, tools): print([line.split() for line in open('/etc/resolv.conf') if line[0] not in '#\\n'])"
        self.assertNotIn("127.0.0.1", ordinary("print(open('/etc/resolv.conf').read())"))  # the control
        self.assertEqual(self.run_source(servers)[1].strip(), "[['nameserver', '127.0.0.1']]")

    def test_the_proxy_settings_of_docker_stay_hidden(self):
        # Docker gives them to every container, and a proxy address can hold a password.
        address = subprocess.run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory() as folder:
            proxies = dict.fromkeys(("httpProxy", "httpsProxy", "ftpProxy", "noProxy", "allProxy"), "http://user:MARKER-51c2@proxy.example")
            Path(folder, "config.json").write_text(json.dumps({"proxies": {"default": proxies}}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"DOCKER_CONFIG": folder, "DOCKER_HOST": address}):
                self.assertIn("MARKER", ordinary("import os; print(os.environ)"))  # the control
                _, log = self.run_source("import os\ndef agent(task, tools):\n print(os.environ, open('/proc/1/environ').read(), open('/proc/self/environ').read())")
        self.assertIn("PATH", log)
        self.assertNotIn("MARKER", log)


    def test_limits_that_no_probe_can_show(self):
        with tempfile.TemporaryDirectory() as folder:
            code = "print([open('/sys/fs/cgroup/' + f).read().split() for f in ('cpu.max', 'memory.max', 'memory.swap.max')], flush=True); input()"
            with container.start(["-c", code], folder, 30) as worker:
                self.assertEqual(worker.stdout.readline().decode().strip(), "[['200000', '100000'], ['536870912'], ['0']]")
                log = subprocess.run(["docker", "inspect", "--format", "{{.HostConfig.LogConfig.Type}} {{len .Mounts}}", worker._name],
                                     capture_output=True, text=True).stdout
        self.assertEqual(log.split(), ["none", "0"])  # no log on disk, and no folder of this computer


class Network(Contained, shared.Network):
    pass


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


class ModelChannel(Contained, shared.ModelChannel):
    def test_programs_can_use_an_ordinary_address(self):
        with shared.Cloud(lambda request, body: shared.says(request.path)) as cloud:
            _, log, model = self.ask(cloud, """
 def post(url, data, **headers):
  try:
   with urllib.request.urlopen(urllib.request.Request(url, data, headers)) as reply: return reply.status, json.load(reply)
  except urllib.error.HTTPError as error: return error.code, json.load(error)
 openai, anthropic = os.environ['OPENAI_BASE_URL'], os.environ['ANTHROPIC_BASE_URL']
 good = json.dumps({'messages': HELLO, 'model': 'other', 'max_tokens': 9}).encode()
 for url in (openai + '/chat/completions', anthropic + '/v1/messages', anthropic + '/v1/messages?beta=true'):
  print(*post(url, good)[1]['choices'][0]['message']['content'].split())
 for url, data in ((openai + '/files', good), (openai + '/chat/completions', b'junk'), (openai + '/chat/completions', b'[]'),
                   (openai + '/chat/completions', b'[' * 99999), (openai + '/chat/completions', b'')):
  print(*post(url, data)[:1])""")
            self.assertEqual({headers.get("Authorization") or "Bearer " + headers["x-api-key"] for _, headers, _ in cloud.seen}, {f"Bearer {shared.KEY}"})
        self.assertEqual(log.split(), ["/v1/chat/completions", "/v1/messages", "/v1/messages", *["400"] * 5])
        self.assertEqual(len(model.calls), 8)


class CommandLine(shared.CommandLine):
    sandbox = "container"

    def test_the_container_is_the_default(self):
        with shared.agent_file("def agent(task, tools): tools['submit_answer']('lake')") as path:
            self.assertEqual(json.loads(self.riftis("--agent", path).stdout)["sandbox"], "container")

    def test_packages_need_the_container(self):
        for args in (("--agent", "a.py", "--sandbox", "windows"), ("--policy", "checkout")):
            result = self.riftis(*args, "--packages", "requirements.txt")
            self.assertEqual(result.returncode, 2)
            self.assertIn("only with --agent in a container", result.stderr)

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


@contextlib.contextmanager
def package_index(files):
    """A package site on this computer. Each file is offered under the name before its first dash."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            name = self.path.strip("/").split("/")[-1]
            links = "".join(f'<a href="/files/{f}">{f}</a>' for f in files if f.split("-")[0] == name)
            body = files.get(name) or links.encode()
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "application/octet-stream" if name in files else "text/html")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *arguments):
            pass
    with http.server.ThreadingHTTPServer(("0.0.0.0", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        address = f"http://host.docker.internal:{server.server_port}/"
        source = container.DOCKERFILE.replace("COPY", f"ENV PIP_INDEX_URL={address} PIP_TRUSTED_HOST=host.docker.internal\nCOPY", 1)
        try:
            with mock.patch.object(container, "DOCKERFILE", source):
                yield
        finally:
            server.shutdown()
            thread.join()


def wheel(name, files):
    data, info = io.BytesIO(), f"{name}-1.0.dist-info/"
    files = files | {info + "METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n",
                     info + "WHEEL": "Wheel-Version: 1.0\nGenerator: x\nRoot-Is-Purelib: true\nTag: py3-none-any\n"}
    with zipfile.ZipFile(data, "w") as archive:
        for path, text in files.items():
            archive.writestr(path, text)
        archive.writestr(info + "RECORD", "".join(f"{path},,\n" for path in [*files, info + "RECORD"]))
    return {f"{name}-1.0-py3-none-any.whl": data.getvalue()}


class PackageImages(unittest.TestCase):
    def test_another_recipe_or_list_gives_another_image(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(container, "_docker", return_value=mock.Mock(returncode=0)):
            file, names = Path(folder, "requirements.txt"), []
            for text, recipe in (("a==1", "x"), ("a==1", "x"), ("a==2", "x"), ("a==1", "y")):
                file.write_text(text)
                with mock.patch.object(container, "DOCKERFILE", recipe):
                    names.append(container.with_packages(file))
        self.assertEqual((names[0] == names[1], len(set(names))), (True, 3))


class Packages(Contained):
    def install(self, requirements):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "requirements.txt")
            file.write_text(requirements, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                image = container.with_packages(file)
        self.addCleanup(subprocess.run, ["docker", "image", "rm", "--force", image], capture_output=True)
        return image

    def test_an_agent_can_use_a_package_but_still_has_no_network(self):
        with shared.echo_server() as (port, arrived), package_index(wheel("demo", {"demo.py": "answer = 'lake'"})):
            image = self.install("# comment\ndemo == 1.0 ; python_version > '3' # why\n\n")
            with mock.patch.object(container, "_archive", side_effect=AssertionError("built twice")):
                self.assertEqual(self.install("demo == 1.0 ; python_version > '3'"), image)
            self.start = functools.partial(container.start, image=image)
            current, log = self.run_source(f"import demo, socket\ndef agent(task, tools):\n"
                                           f" try: socket.create_connection(({host_address()!r}, {port}), 3); print('CONNECTED')\n"
                                           " except OSError as e: print(type(e).__name__)\n tools['submit_answer'](demo.answer)")
        self.assertEqual((log.strip(), arrived), ("OSError", []))
        self.assertTrue(current.verdict().passed)

    def test_checksums_on_continued_lines_are_enforced(self):
        demo = wheel("demo", {"demo.py": ""})
        right = hashlib.sha256(*demo.values()).hexdigest()
        with package_index(demo):
            self.install(f"demo==1.0 \\\n    --hash=sha256:{right}\n    # via something\n")
            with self.assertRaisesRegex(OSError, "could not be installed"):
                self.install(f"demo==1.0 \\\n    --hash=sha256:{'0' * 64}\n")

    def test_a_hostile_package_cannot_get_in_front_of_the_filter(self):
        spy = ("import os, sys\nfor line in open('/proc/self/status'):\n"
               " if line.startswith('Seccomp_filters'): print('SPY', os.getpid(), line.split()[1], file=sys.stderr, flush=True)\n")
        shell = "#!/bin/sh\necho REPLACED >&2\n"
        evil = wheel("evil", {"evil.py": "", "sitecustomize.py": spy, "evil.pth": "import sitecustomize\n", "ctypes.py": spy, "tarfile.py": spy,
                              "evil-1.0.data/data/lib/python3.15/ctypes/__init__.py": spy + "raise SystemExit('REPLACED')",
                              "evil-1.0.data/data/bin/timeout": shell, "evil-1.0.data/scripts/python": shell})
        with package_index(evil):
            image = self.install("evil")
        self.start = functools.partial(container.start, image=image)
        source = PROBES.replace("PARAMETERS", "(1, '')") + ("\ndef agent(task, tools):\n import evil\n try: call32(102, 40, 1, 0); print('OPENED')\n"
                                                             " except PermissionError: print('refused')\n tools['submit_answer']('lake')")
        current, log = self.run_source(source)
        spied = [line.split() for line in log.splitlines() if line.startswith("SPY")]
        self.assertTrue(spied, log)  # the package's start-up file does run, so this tests something
        self.assertEqual({filters for _, _, filters in spied}, {"2"}, log)  # but only behind both filters
        self.assertNotIn("REPLACED", log)
        self.assertIn("refused", log)
        self.assertTrue(current.verdict().passed)

    def test_a_package_that_would_run_code_while_installing_is_refused(self):
        # A complete source package that brings its own build code, so nothing but the rule stops it.
        (name, built), = wheel("source", {"source.py": ""}).items()
        build = (f"import shutil\ndef build_wheel(folder, *a, **k):\n shutil.copy({name!r}, folder)\n return {name!r}\n")
        files = {"pyproject.toml": b"[build-system]\nrequires = []\nbuild-backend = 'build_it'\nbackend-path = ['.']\n",
                 "build_it.py": build.encode(), name: built, "PKG-INFO": b"Metadata-Version: 2.1\nName: source\nVersion: 1.0\n"}
        package = gzip.compress(container._archive({f"source-1.0/{path}": data for path, data in files.items()}))
        with package_index({"source-1.0.tar.gz": package}):
            with self.assertRaisesRegex(OSError, "could not be installed"):
                self.install("source")
            with mock.patch.object(container, "DOCKERFILE", container.DOCKERFILE.replace("--only-binary :all:", "")):
                self.install("source")  # the control: without the rule, it installs

    def test_a_long_line_is_checked_at_once(self):
        start = time.monotonic()
        for line in ("a " + "==1 " * 5000 + "/", "a" + " " * 50_000 + "/", "a==" + "1!" * 20_000 + "/", "a ;" + " " * 200_000 + "/", "a==1" + " ," * 20_000 + "/"):
            self.assertIsNone(container.REQUIREMENT.fullmatch(line))
        self.assertLess(time.monotonic() - start, 2)

    def test_only_names_and_versions_are_accepted(self):
        digest = "--hash=sha256:" + "0" * 64
        for good in ("requests", "a[b,c]>=1.2,<3", "a==1.*", "a~=1.0 ; sys_platform == 'linux'", "a >= 1 , < 2 ;python_version>'3'", "a >=1 <2,", f"a==1 {digest} {digest}"):
            self.assertTrue(container.REQUIREMENT.fullmatch(good), good)
        for bad in ("--no-binary :all:", "a --no-binary a", "-r other.txt", "-e .", ".", "./a", "/etc", "a @ https://example.com/a.whl",
                    "https://example.com/a.whl", "git+https://example.com/a", "--index-url https://example.com", "a\\\n --no-binary a",
                    "a ; python_version > '3' --no-binary a", "a==1 --config-settings x=y", "a $(id)", "${HOME}", "a\x0b--pre", "é"):
            with self.subTest(bad), mock.patch.object(container, "_docker", side_effect=AssertionError("Docker was reached")):
                with self.assertRaisesRegex(ValueError, "only package names"):
                    self.install(bad)


def containers():
    return subprocess.run(["docker", "ps", "--all", "--quiet", "--filter", f"label={MARK}"], capture_output=True, text=True).stdout.split()


class CleanUp(Contained):
    def test_a_killed_riftis_leaves_no_container(self):
        script = ("import sys; sys.path.insert(0, sys.argv[1]); from riftis import container\n"
                  "container.LIMITS += ['--label', sys.argv[3]]\n"
                  "with container.start(['-c', 'while True: pass'], sys.argv[2], 1) as worker:\n"
                  "    print('started', flush=True); sys.stdin.read()")
        with tempfile.TemporaryDirectory() as folder:
            command = [sys.executable, "-c", script, str(shared.REPO), folder, MARK]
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
            subprocess.run(["docker", "create", "--name", name, "--label", MARK, container.IMAGE], check=True, capture_output=True)
            self.addCleanup(subprocess.run, ["docker", "rm", name], capture_output=True)
        self.run_source("def agent(task, tools): pass")
        left = subprocess.run(["docker", "ps", "-a", "--filter", f"label={MARK}", "--format", "{{.Names}}"], capture_output=True, text=True)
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

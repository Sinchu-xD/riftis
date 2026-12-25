"""Start one Python process in a throwaway Linux container that shows nothing of this computer except its processor.

No folder is shared with the container, because Linux would show the agent its full path on this computer.
The files go in through the pipe instead.
"""
import contextlib
import hashlib
import io
import re
import subprocess
import tarfile
import threading
import time
import uuid
from pathlib import Path

# Pinned, so that every run gets exactly the same environment.
IMAGE = "python:3.15-slim@sha256:614f36057c9e5cc2d5e0f537d9e6986170e27bc010d05aefe969ab3e11da9f5f"
# Without the DNS options, Docker would show the agent the name servers and domains of this network.
LIMITS = ["--network", "none", "--dns", "127.0.0.1", "--dns-search", ".", "--read-only", "--tmpfs", "/work:size=64m,mode=1777", "--workdir", "/work",
          "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
          "--security-opt", "seccomp=builtin", "--memory", "512m", "--memory-swap", "512m", "--cpus", "2",
          "--pids-limit", "64", "--env", "HOME=/work", "--hostname", "riftis", "--log-driver", "none"]  # a log could fill the disk

# Packages are installed before the run, while there is a network but no agent. Only ready-made packages are allowed,
# because the others run their own code during the installation. They get a folder of their own, so that none of them
# can replace a part of Python.
DOCKERFILE = f"""FROM {IMAGE}
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action ignore --only-binary :all: \\
    --target /packages --requirement /requirements.txt \\
    && python -c "import site; open(site.getsitepackages()[0] + '/riftis.pth', 'w').write('/packages')"
"""
# A name, versions, a condition and checksums. Options, links and paths could switch the rules above off.
# The `*+` never gives anything back, so a long line cannot take long.
REQUIREMENT = re.compile(r"[A-Z0-9][\w.-]*(\[[\w., -]*\])?(\s*(===|[=<>!~]=|[<>])\s*[\w.*+!-]+(\s*,)?)*(\s*;[\w\s.'\"<>=!~()]*+)?"
                         r"(\s*+(?<=\s)--hash=sha256:[0-9a-f]{64})*", re.ASCII | re.IGNORECASE)

# Docker's own filter misses one 32-bit call that opens a channel (VSOCK) to the machine that runs the containers.
# So before the agent exists, this adds a filter that allows only ordinary 64-bit calls. Nothing can remove it later.
BOOT = r"""
import ctypes, io, os, struct, sys, tarfile
rules = struct.pack("<" + "HBBI" * 5, 0x20, 0, 0, 4,       # load the architecture of the call
                    0x15, 2, 0, 0xC000003E,           # is it 64-bit x86? Then go to the last rule
                    0x15, 1, 0, 0xC00000B7,           # or 64-bit ARM?
                    6, 0, 0, 0x50001,                 # no: "operation not permitted"
                    6, 0, 0, 0x7FFF0000)              # yes: allow, if Docker's filter does too
buffer = ctypes.create_string_buffer(rules, len(rules))
program = ctypes.create_string_buffer(struct.pack("@HP", 5, ctypes.addressof(buffer)))
if ctypes.CDLL(None).prctl(22, ctypes.c_ulong(2), program, ctypes.c_ulong(0), ctypes.c_ulong(0)):
    sys.exit("the system call filter was refused")
seconds, size, *arguments = sys.argv[1:]
files = b""
while len(files) < int(size):
    files += os.read(0, int(size) - len(files)) or sys.exit("the files did not arrive")
tarfile.open(fileobj=io.BytesIO(files)).extractall(filter="data")
# Docker passes on the proxy settings of this computer, which can hold a password.
known = {name: os.environ[name] for name in ("HOME", "HOSTNAME", "LANG", "PATH", "PYTHON_SHA256", "PYTHON_VERSION") if name in os.environ}
os.execvpe("timeout", ["timeout", "-s", "KILL", seconds, sys.executable, "-I", "-B", "-X", "utf8", *arguments], known)
"""


class Worker:
    """A running container and the three pipes that connect it to Riftis."""

    def __init__(self, name, client):
        self._name, self._client = name, client
        self.stdin, self.stdout, self.stderr = client.stdin, io.BufferedReader(client.stdout), io.BufferedReader(client.stderr)

    def kill(self):
        # Docker cannot finish removing the container while output is still waiting to be read.
        drain = threading.Thread(target=self._discard_output)
        drain.start()
        try:
            _docker("rm", "--force", self._name)  # it may be gone already
            self._client.wait(2)  # it still has to pass on the last output
        except (OSError, subprocess.TimeoutExpired):
            self._client.kill()  # Docker does not answer; the container ends at its own time limit
        drain.join()

    def _discard_output(self):
        with contextlib.suppress(OSError, ValueError):  # already closed
            while self.stdout.read1(65536):
                pass


def with_packages(file):
    """Install the packages listed in this requirements file. Returns an image for `start`, and reuses it next time."""
    text = re.sub(r"\\\r?\n", " ", Path(file).read_text(encoding="utf-8"))  # join continued lines
    lines = [line for line in (re.sub(r"(^|\s)#.*", "", line).strip() for line in text.splitlines()) if line]
    for line in lines:
        if not REQUIREMENT.fullmatch(line):
            raise ValueError(f"only package names and versions are allowed in {file}, not {line[:100]!r}")
    requirements = "\n".join(lines) + "\n"
    image = f"riftis-packages:{hashlib.sha256((DOCKERFILE + requirements).encode()).hexdigest()[:32]}"
    _get_image()
    if _docker("image", "inspect", image).returncode:
        context = _archive({"Dockerfile": DOCKERFILE.encode(), "requirements.txt": requirements.encode()})
        # Docker shows its progress, and pip's reason if a package cannot be installed.
        if subprocess.run(["docker", "build", "--tag", image, "-"], input=context, stdout=subprocess.DEVNULL).returncode:
            raise OSError(f"the packages in {file} could not be installed")
    return image


@contextlib.contextmanager
def start(arguments, folder, seconds, image=IMAGE, hosts=()):
    """Run Python with these arguments on a copy of the files in `folder`. It ends by itself soon after `seconds`.

    `hosts` are the website names that lead back into the container.
    """
    _get_image()
    _forget_dead_runs()
    files = _archive({file.name: file.read_bytes() for file in Path(folder).iterdir()})
    name = f"riftis-{int(time.time() + seconds) + 60}-{uuid.uuid4().hex}"
    # The limit inside the container only matters if Riftis is killed and cannot stop the container itself.
    # -S matters: without it, Python would run a package's own start-up file before the filter exists.
    _checked("create", "--rm", "--interactive", "--pull", "never", "--name", name, *LIMITS,
             *(f"--add-host={host}:127.0.0.1" for host in hosts), image,
             "python", "-I", "-S", "-c", BOOT, str(seconds + 5), str(len(files)), *arguments)
    with contextlib.ExitStack() as cleanup:
        client = cleanup.enter_context(subprocess.Popen(
            ["docker", "start", "--attach", "--interactive", name], bufsize=0,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        worker = Worker(name, client)
        cleanup.callback(worker.kill)
        try:
            rest = memoryview(files)
            while rest:
                rest = rest[worker.stdin.write(rest):]
        except OSError:
            raise OSError(f"the container did not start: {worker.stderr.read().decode(errors='replace')}") from None
        yield worker


def _archive(files):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive:
        for name, content in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))
    return data.getvalue()


def _forget_dead_runs():
    """Remove containers that are long past their time, because their Riftis was killed and the agent stopped the timer."""
    for name in _docker("ps", "--all", "--filter", "name=riftis-", "--format", "{{.Names}}").stdout.split():
        ours = re.fullmatch(r"riftis-(\d+)-[0-9a-f]{32}", name)
        if ours and int(ours[1]) < time.time():
            _docker("rm", "--force", name)


def _get_image():
    found = _docker("image", "inspect", IMAGE)
    if found.returncode and "no such image" in found.stderr.lower():
        # Once, before any agent runs. Docker shows its progress.
        if subprocess.run(["docker", "pull", IMAGE], stdout=subprocess.DEVNULL).returncode:
            raise OSError("Docker could not download the Python image")
    elif found.returncode:
        raise OSError(f"Docker is not ready. Start it, or use --sandbox windows. {found.stderr.strip()}")


def _checked(*arguments):
    result = _docker(*arguments)
    if result.returncode:
        raise OSError(f"Docker refused: {result.stderr.strip()}")


def _docker(*arguments):
    try:
        return subprocess.run(["docker", *arguments], capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    except FileNotFoundError:
        raise OSError("Docker is not installed. Install it, or use --sandbox windows.") from None
    except subprocess.TimeoutExpired:
        raise OSError("Docker does not answer") from None

"""Start one Python process that Windows itself keeps away from the network, your files and your settings.

Five Windows features work together, and none needs administrator rights:
- an AppContainer with no capabilities blocks the network and personal files;
- removing the last privilege blocks every new socket. The AppContainer alone is not enough: Windows checks only the
  first UDP message between two ports, so an agent could reuse the port of a program that was allowed;
- a restricted token also blocks the user's registry, where saved environment variables may hold keys;
- a mitigation policy blocks the screen and every other window call;
- a job object limits memory, forbids child processes and kills the worker if Riftis stops.
"""
import contextlib
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from ctypes import wintypes
from pathlib import Path

if sys.platform != "win32":  # refuse rather than run an agent without real isolation
    raise ImportError("this sandbox works only on Windows")
import msvcrt

MEMORY_LIMIT = 512 * 1024 * 1024
RUNS = Path(__file__).resolve().parent.parent / "runs"
USERS, APP_PACKAGES = "S-1-5-32-545", "S-1-15-2-1"
NOT_COPIED = ("test", "site-packages", "idlelib", "tkinter", "turtledemo", "ensurepip", "__pycache__", "_test*", "_ctypes_test*")

# Runs before the agent exists. Without its last privilege the process cannot open a file by its full path, so this
# keeps Python's own library in memory. It must not leave a socket open, because an open one would keep working.
BOOT = r"""
import importlib, importlib.abc, importlib.util, io, os, sys, zipfile
import tokenize  # the library below needs it to read any module, itself included
class Library(importlib.abc.ExecutionLoader, importlib.abc.MetaPathFinder):
    def __init__(self, archive):
        self.archive = zipfile.ZipFile(io.BytesIO(archive))
        self.names = set(self.archive.namelist())
    def find(self, name):
        path = name.replace(".", "/")
        return next((p for p in (path + "/__init__.py", path + ".py") if p in self.names), None)
    def find_spec(self, name, path=None, target=None):
        return importlib.util.spec_from_loader(name, self) if self.find(name) else None
    def is_package(self, name):
        return self.find(name).endswith("/__init__.py")
    def get_filename(self, name):
        return os.path.join(sys.prefix, "Lib", *self.find(name).split("/"))
    def get_source(self, name):
        return importlib.util.decode_source(self.archive.read(self.find(name)))
for file in os.listdir(os.path.join(sys.prefix, "DLLs")):
    if file.endswith(".pyd") and file != "_asyncio.pyd":  # slow to load, and asyncio cannot run without sockets
        try:
            importlib.import_module(file.split(".")[0])
        except ImportError:  # a few need the screen, which is blocked
            pass
with open(os.path.join(sys.prefix, "library.zip"), "rb") as file:
    sys.meta_path[2:] = [Library(file.read())]  # after the built-in and frozen modules
sys.argv = sys.argv[1:]
with open(sys.argv[0], "rb") as file:
    program = compile(file.read(), sys.argv[0], "exec")
os.write(1, b"R")
if os.read(0, 1) == b"G":  # the privilege is gone
    exec(program, {"__name__": "__main__"})
"""

DWORD, HANDLE, PTR, SIZE = wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t


class SidAndAttributes(ctypes.Structure):
    _fields_ = [("sid", PTR), ("attributes", DWORD)]


class SecurityCapabilities(ctypes.Structure):
    _fields_ = [("container", PTR), ("capabilities", PTR), ("count", DWORD), ("reserved", DWORD)]


class StartupInfoEx(ctypes.Structure):
    _fields_ = [("size", DWORD), ("reserved", PTR), ("desktop", PTR), ("title", PTR), ("position", DWORD * 7),
                ("flags", DWORD), ("show", wintypes.WORD), ("reserved_size", wintypes.WORD), ("reserved2", PTR),
                ("stdin", HANDLE), ("stdout", HANDLE), ("stderr", HANDLE), ("attributes", PTR)]


class ProcessInformation(ctypes.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("process_id", DWORD), ("thread_id", DWORD)]


class JobLimits(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", DWORD),
                ("min_working_set", SIZE), ("max_working_set", SIZE), ("processes", DWORD), ("affinity", SIZE),
                ("priority", DWORD), ("scheduling", DWORD), ("io", ctypes.c_uint64 * 6), ("process_memory", SIZE),
                ("job_memory", SIZE), ("peak_process_memory", SIZE), ("peak_job_memory", SIZE)]


def _checked(result, function, arguments):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def _function(library, name, *argtypes, restype=wintypes.BOOL):
    function = getattr(ctypes.WinDLL(library, use_last_error=True), name)
    function.argtypes, function.restype, function.errcheck = argtypes, restype, _checked
    return function


_close = _function("kernel32", "CloseHandle", HANDLE)
_current_process = _function("kernel32", "GetCurrentProcess", restype=HANDLE)
_open_process = ctypes.WinDLL("kernel32").OpenProcess
_open_process.argtypes, _open_process.restype = (DWORD, wintypes.BOOL, DWORD), HANDLE
_wait = ctypes.WinDLL("kernel32").WaitForSingleObject
_wait.argtypes = HANDLE, DWORD
_local_free = ctypes.WinDLL("kernel32").LocalFree
_local_free.argtypes = (PTR,)
_create_job = _function("kernel32", "CreateJobObjectW", PTR, wintypes.LPCWSTR, restype=HANDLE)
_set_job = _function("kernel32", "SetInformationJobObject", HANDLE, ctypes.c_int, PTR, DWORD)
_kill_job = _function("kernel32", "TerminateJobObject", HANDLE, wintypes.UINT)
_init_attributes = ctypes.WinDLL("kernel32", use_last_error=True).InitializeProcThreadAttributeList
_init_attributes.argtypes = PTR, DWORD, DWORD, PTR
_set_attribute = _function("kernel32", "UpdateProcThreadAttribute", PTR, DWORD, SIZE, PTR, SIZE, PTR, PTR)
_free_attributes = ctypes.WinDLL("kernel32").DeleteProcThreadAttributeList
_free_attributes.argtypes, _free_attributes.restype = (PTR,), None
_open_token = _function("advapi32", "OpenProcessToken", HANDLE, DWORD, PTR)
_token_info = _function("advapi32", "GetTokenInformation", HANDLE, ctypes.c_int, PTR, DWORD, PTR)
_set_token_info = _function("advapi32", "SetTokenInformation", HANDLE, ctypes.c_int, PTR, DWORD)
_adjust_privileges = _function("advapi32", "AdjustTokenPrivileges", HANDLE, wintypes.BOOL, PTR, DWORD, PTR, PTR)
_restrict_token = _function("advapi32", "CreateRestrictedToken", HANDLE, DWORD, DWORD, PTR, DWORD, PTR, DWORD, PTR, PTR)
_sid_to_text = _function("advapi32", "ConvertSidToStringSidW", PTR, PTR)
_text_to_sid = _function("advapi32", "ConvertStringSidToSidW", wintypes.LPCWSTR, PTR)
_text_to_descriptor = _function("advapi32", "ConvertStringSecurityDescriptorToSecurityDescriptorW",
                                wintypes.LPCWSTR, DWORD, PTR, PTR)
_get_dacl = _function("advapi32", "GetSecurityDescriptorDacl", PTR, PTR, PTR, PTR)
_free_sid = ctypes.WinDLL("advapi32").FreeSid
_free_sid.argtypes = (PTR,)
_create_process = _function("advapi32", "CreateProcessAsUserW", HANDLE, wintypes.LPCWSTR, wintypes.LPWSTR, PTR, PTR,
                            wintypes.BOOL, DWORD, PTR, wintypes.LPCWSTR, PTR, PTR)
_create_profile = ctypes.WinDLL("userenv").CreateAppContainerProfile
_create_profile.argtypes = wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, PTR, DWORD, PTR
_create_profile.restype = ctypes.HRESULT  # ctypes raises OSError when this reports a failure
_delete_profile = ctypes.WinDLL("userenv").DeleteAppContainerProfile
_delete_profile.argtypes, _delete_profile.restype = (wintypes.LPCWSTR,), ctypes.HRESULT


class OnePrivilege(ctypes.Structure):
    _fields_ = [("count", DWORD), ("low", DWORD), ("high", wintypes.LONG), ("attributes", DWORD)]


class Worker:
    """A running sandboxed process and the three pipes that connect it to Riftis."""

    def __init__(self, job, stdin, stdout, stderr):
        self._job, self.stdin, self.stdout, self.stderr = job, stdin, stdout, stderr

    def kill(self):
        _kill_job(self._job, 1)


@contextlib.contextmanager
def start(arguments, folder, seconds=None):
    """Run a Python file from `folder` with these arguments. The process can read the files there but not change them.

    `seconds` is not needed here: Windows ends the process together with Riftis.
    """
    python = _runtime() / "python.exe"
    with contextlib.ExitStack() as cleanup:
        _forget_dead_runs()
        name, container = f"riftis.{os.getpid()}.{uuid.uuid4().hex}", PTR()
        _create_profile(name, name, name, None, 0, ctypes.byref(container))
        cleanup.callback(_delete_profile, name)
        cleanup.callback(_free_sid, container)
        container_text = _text(container)
        token, login = _reduced_token(cleanup, container_text)
        _allow_reading(folder, login, container_text)
        job = _limited_job(cleanup)

        ours, theirs = [], []
        for mode in ("wb", "rb", "rb"):  # stdin, stdout, stderr as seen from this side
            reader, writer = os.pipe()
            own, other = (writer, reader) if mode == "wb" else (reader, writer)
            ours.append(cleanup.enter_context(os.fdopen(own, mode, buffering=0 if mode == "wb" else -1)))
            theirs.append(os.fdopen(other, "rb" if mode == "wb" else "wb", buffering=0))
            cleanup.callback(theirs[-1].close)
            os.set_handle_inheritable(msvcrt.get_osfhandle(other), True)
        handles = (HANDLE * 3)(*(msvcrt.get_osfhandle(pipe.fileno()) for pipe in theirs))

        attributes = _attributes(cleanup, {
            0x20009: SecurityCapabilities(container, None, 0, 0),
            0x20002: handles,  # nothing else that Riftis has open can be inherited
            0x20007: ctypes.c_uint64(1 << 28),  # no window, screen or clipboard system calls
            0x2000D: (HANDLE * 1)(job)})
        startup = StartupInfoEx(size=ctypes.sizeof(StartupInfoEx), flags=0x100, stdin=handles[0], stdout=handles[1],
                                stderr=handles[2], attributes=ctypes.addressof(attributes))
        # The process gets these variables only. Windows insists on LOCALAPPDATA for an AppContainer.
        environment = ctypes.create_unicode_buffer(f"LOCALAPPDATA={folder}\0SYSTEMROOT={os.environ['SYSTEMROOT']}\0")
        command = subprocess.list2cmdline([str(python), "-I", "-B", "-X", "utf8", "-c", BOOT, *arguments])
        flags = 0x80000 | 0x400 | 0x08000000  # extended startup, Unicode environment, no console window
        process = ProcessInformation()
        _create_process(token, str(python), ctypes.create_unicode_buffer(command), None, None, True, flags,
                        environment, str(folder), ctypes.byref(startup), ctypes.byref(process))
        cleanup.callback(_close, process.process)
        _close(process.thread)
        for pipe in theirs:
            pipe.close()  # so that reading ends when the worker does
        worker = Worker(job, *ours)
        cleanup.callback(_wait, process.process, 10_000)  # its files stay locked until it is gone
        cleanup.callback(worker.kill)
        if worker.stdout.read(1) != b"R":
            raise OSError(f"the sandbox did not start: {worker.stderr.read().decode(errors='replace')}")
        _remove_last_privilege(process.process)
        worker.stdin.write(b"G")
        yield worker


def _forget_dead_runs():
    """Remove the empty profiles of runs whose Riftis process was killed before it could clean up."""
    for folder in (Path(os.environ["LOCALAPPDATA"]) / "Packages").glob("riftis.*.*"):
        owner = folder.name.split(".")[1]
        process = _open_process(0x100000, False, int(owner)) if owner.isdecimal() else None
        if process:
            running = _wait(process, 0) != 0
            _close(process)
            if running:
                continue
        with contextlib.suppress(OSError):  # another run may be removing it too
            _delete_profile(folder.name)


def _runtime():
    """A private copy of Python that a sandbox may read, so the installed one keeps its permissions."""
    target = RUNS / f"sandbox-python-{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if target.exists():
        return target
    RUNS.mkdir(exist_ok=True)
    source = Path(sys.base_prefix)
    with tempfile.TemporaryDirectory(dir=RUNS, prefix="copy-", ignore_cleanup_errors=True) as scratch:
        copy = Path(scratch) / "python"
        copy.mkdir()
        _allow_reading(copy, USERS, APP_PACKAGES)  # before copying, so that every file inherits it
        for file in source.iterdir():
            if file.suffix in (".exe", ".dll"):
                shutil.copy(file, copy)
        for name in ("DLLs", "Lib"):
            shutil.copytree(source / name, copy / name, ignore=shutil.ignore_patterns(*NOT_COPIED))
        with zipfile.ZipFile(copy / "library.zip", "w", zipfile.ZIP_DEFLATED) as library:
            for file in (copy / "Lib").rglob("*.py"):
                library.write(file, file.relative_to(copy / "Lib"))
        try:
            copy.rename(target)  # one step, so nobody can see a half-finished copy
        except OSError:
            if not target.exists():  # otherwise another run finished first
                raise
    return target


def _allow_reading(folder, *sids):
    icacls = Path(os.environ["SYSTEMROOT"]) / "System32" / "icacls.exe"
    grants = [part for sid in sids for part in ("/grant", f"*{sid}:(OI)(CI)RX")]
    subprocess.run([icacls, folder, *grants, "/Q"], check=True, capture_output=True)


def _text(sid):
    text = wintypes.LPWSTR()
    _sid_to_text(sid, ctypes.byref(text))
    try:
        return text.value
    finally:
        _local_free(text)


def _reduced_token(cleanup, container):
    """This user's token, limited to what every user of the computer may open, and the ID of this login session."""
    token, reduced = HANDLE(), HANDLE()
    _open_token(_current_process(), 0x8B, ctypes.byref(token))  # assign, duplicate, query, change defaults
    cleanup.callback(_close, token)
    size = DWORD()
    buffer = ctypes.create_string_buffer(64 * 1024)
    _token_info(token, 2, buffer, len(buffer), ctypes.byref(size))
    count = DWORD.from_buffer(buffer).value
    groups = (SidAndAttributes * count).from_buffer(buffer, ctypes.sizeof(PTR))
    logon = next(g.sid for g in groups if _text(g.sid).startswith("S-1-5-5-"))
    allowed = (SidAndAttributes * 3)()
    for entry, text in zip(allowed, ("S-1-1-0", USERS)):
        sid = PTR()
        _text_to_sid(text, ctypes.byref(sid))
        cleanup.callback(_local_free, sid)
        entry.sid = sid
    allowed[2].sid = logon
    _restrict_token(token, 1, 0, None, 0, None, len(allowed), allowed, ctypes.byref(reduced))  # 1 = drop privileges
    cleanup.callback(_close, reduced)
    # What the process creates for itself must be open to it, and only to it.
    descriptor, dacl, present, defaulted = PTR(), PTR(), wintypes.BOOL(), wintypes.BOOL()
    rules = f"D:(A;;GA;;;SY)(A;;GA;;;{_text(logon)})(A;;GA;;;{container})"
    _text_to_descriptor(rules, 1, ctypes.byref(descriptor), None)
    cleanup.callback(_local_free, descriptor)
    _get_dacl(descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted))
    _set_token_info(reduced, 6, ctypes.byref(dacl), ctypes.sizeof(dacl))
    return reduced, _text(logon)


def _remove_last_privilege(process):
    """Take "bypass traverse checking" away for good. Every full path, and every network device, then needs permission."""
    token = HANDLE()
    _open_token(process, 0x28, ctypes.byref(token))  # adjust privileges, query
    try:
        _adjust_privileges(token, False, ctypes.byref(OnePrivilege(1, 23, 0, 4)), 0, None, None)  # 4 = remove
        if ctypes.get_last_error():  # it reports success even if it removed nothing
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        _close(token)


def _limited_job(cleanup):
    job = _create_job(None, None)
    cleanup.callback(_close, job)
    # Kill on close, memory limit, one process, and no error dialogs.
    limits = JobLimits(flags=0x2000 | 0x200 | 0x8 | 0x400, processes=1, job_memory=MEMORY_LIMIT)
    _set_job(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    return job


def _attributes(cleanup, values):
    size = SIZE()
    _init_attributes(None, len(values), 0, ctypes.byref(size))  # the first call only reports the size
    attributes = ctypes.create_string_buffer(size.value)
    if not _init_attributes(attributes, len(values), 0, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    cleanup.callback(_free_attributes, attributes)
    for key, value in values.items():
        _set_attribute(attributes, 0, key, ctypes.byref(value), ctypes.sizeof(value), None, None)
    cleanup.callback(values.clear)  # Windows keeps pointers to these until the process has started
    return attributes

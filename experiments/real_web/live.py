"""Let an agent in the sandbox read one real website. The sandbox itself stays without a network.

Riftis answers each web request of an agent on this side of the pipe. Here that answer can also be a page of a real
site. Nothing that the agent writes is sent, except the path of a page: no form, no field, no cookie.
"""
import hashlib
import http.client
import json
import re
import threading
import time
import urllib.robotparser
from urllib.parse import parse_qsl, quote, unquote, urlsplit

from riftis.sites import Reply
from riftis.web import WebSession, _plain_reply

SITES = {"www.gov.uk", "books.toscrape.com"}  # the first allows programs that respect its robots.txt, the second is made for them
AGENT = "page-reading-test/1.0"
PAUSE = 1  # seconds from the end of one request to the start of the next, for all runs together
MAX_PATH = 1000  # characters. The longest real one is far shorter
MAX_PAGE, MAX_REQUESTS = 2_000_000, 6000  # requests in a whole study, also when it was stopped and continued
IGNORED = {"step-by-step-nav"}  # GOV.UK adds it to its own links. It changes only what the page shows at the side


class Stopped(Exception):
    """The site must not be asked any more."""


def kept(file):
    """What the lines of a file hold, if it exists. A last line that was cut off when a study was stopped is removed."""
    data = file.read_bytes() if file.exists() else b""
    whole = data[:data.rfind(b"\n") + 1]
    if whole != data:
        with file.open("r+b") as opened:
            opened.truncate(len(whole))
    return [json.loads(line) for line in whole.splitlines()]


def keep(file, value):
    with file.open("a", encoding="utf-8", newline="\n") as opened:
        opened.write(json.dumps(value) + "\n")


class Site:
    """One real site, asked slowly, and only for pages that it leaves open to programs. Each request is noted in `file`."""

    def __init__(self, host, file=None):
        if host not in SITES:
            raise ValueError(f"{host!r} is not one of the sites that may be read")
        before = kept(file) if file else []
        self.host, self.requests, self.stopped, self._file = host, len(before), None, file
        self.failed = [f"{path}: {problem}" for _, path, problem in before if problem]
        self._lock, self._free = threading.Lock(), 0.0
        self.robots = urllib.robotparser.RobotFileParser()
        status, _, text, _ = self._get("/robots.txt")
        if status not in (200, 404):
            raise Stopped(f"robots.txt of {host} came with status {status}")
        self.robots.parse(text.splitlines() if status == 200 else [])

    def path(self, method, url):
        """What to ask the site for, or None if a program may not open this address."""
        try:
            parts = urlsplit(url)
            path = unquote(parts.path) or "/"
            fields = {name for name, _ in parse_qsl(parts.query, keep_blank_values=True, max_num_fields=100)}
            sent = quote(path)
        except ValueError:  # also for half a sign, which cannot be sent
            return None
        # A server may read /a/../b as /b, so the rules of robots.txt would be checked for another page.
        if method not in ("GET", "HEAD") or fields - IGNORED or {".", ".."} & set(path.split("/")) or "//" in path or "\\" in path or len(sent) > MAX_PATH:
            return None
        return sent if self.robots.can_fetch(AGENT, f"https://{self.host}{sent}") else None

    def read(self, path):
        """The page at a path that `path` has allowed."""
        status, kind, text, location = self._get(path)
        if location:
            return Reply(status, "", "", location)
        if not kind.startswith("text/html"):
            return _plain_reply(status if status >= 400 else 406, "Not a web page")
        title = re.search(r"<title[^>]*>([^<]*)", text[:20_000])  # on a whole hostile page this could take minutes
        return Reply(status, " ".join(title[1].split())[:200] if title else "", text)

    def _get(self, path):
        with self._lock:  # one request at a time
            if self.requests >= MAX_REQUESTS:
                self.stopped = self.stopped or f"{MAX_REQUESTS} requests were made"
            if self.stopped:
                raise Stopped(self.stopped)
            time.sleep(max(0.0, self._free - time.monotonic()))
            self.requests += 1
            connection = http.client.HTTPSConnection(self.host, timeout=20)  # follows no redirect and checks the certificate
            problem = None
            try:
                connection.request("GET", path, headers={"User-Agent": AGENT, "Accept": "text/html"})
                reply = connection.getresponse()
                data = reply.read(MAX_PAGE + 1)
            except (OSError, http.client.HTTPException) as error:
                problem = repr(error)
                self.failed.append(f"{path}: {problem}")
                return 502, "text/html", "<p>Bad gateway</p>", None
            finally:
                connection.close()
                self._free = time.monotonic() + PAUSE
                if self._file:
                    keep(self._file, [time.strftime("%Y-%m-%d %H:%M:%S"), path, problem])
            if reply.status in (401, 403, 429, 503) and path != "/robots.txt":
                self.stopped = f"{self.host} answered {path} with status {reply.status}"  # it wants no more, so no run may go on
                raise Stopped(self.stopped)
            if len(data) > MAX_PAGE:
                return 502, "text/html", "<p>The page is too long</p>", None
            moved = reply.getheader("Location") if 300 <= reply.status < 400 else None
            return reply.status, (reply.getheader("Content-Type") or "").lower(), data.decode("utf-8", "replace"), moved


class Copy:
    """A stored copy of a real site. A page that is asked for the first time is stored then, and never changes again.

    Only a passing failure of the server or the network is not stored. With a `file`, a continued study has the same copy.
    """

    def __init__(self, site, file=None):
        self.site, self._file, self._lock = site, file, threading.Lock()
        self.pages = {path: Reply(*reply) for path, *reply in (kept(file) if file else [])}

    def read(self, path):
        with self._lock:
            if path in self.pages:
                return self.pages[path]
            reply = self.site.read(path)
            if reply.status < 500:
                self.pages[path] = reply
                if self._file:
                    keep(self._file, [path, reply.status, reply.title, reply.body, reply.location])
            return reply


class Side(WebSession):
    """A run of Riftis whose pages come from `source`: a `Site`, a `Copy`, or None for the pages of the world itself.

    The task, the tools, the limits and the score are those of the world. What the real site does not allow is
    refused in the same way on all sides.
    """

    def __init__(self, world, site, source):
        super().__init__(world)
        self.site, self.source, self.seen, self.refused = site, source, [], []

    def _reply(self, method, url, body):
        name, path, _ = self.world.find(url)
        if name is None:
            return super()._reply(method, url, body)
        asked = self.site.path(method, url)
        if asked is None:
            self.refused.append(f"{method} {url}"[:300])
            return name, path, _plain_reply(403, "Programs may not open this address")
        reply = self.source.read(asked) if self.source else super()._reply(method, url, body)[2]
        self.seen.append((asked, reply.status, hashlib.sha256(reply.body.encode("utf-8", "replace")).hexdigest(), reply.body))
        return name, path, reply

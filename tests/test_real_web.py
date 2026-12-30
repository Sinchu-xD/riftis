"""The way out to one real site in experiments/real_web, without a network."""
import collections
import contextlib
import dataclasses
import functools
import hashlib
import importlib.util
import io
import json
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from riftis.sites import Reply
from riftis.web import WebSession, load_world

ROOT = Path(__file__).parent.parent
FOLDER = ROOT / "experiments" / "real_web"


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    sys.modules[name] = made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    return made


live = module("live", FOLDER / "live.py")
pilot = module("pilot", FOLDER / "pilot.py")
example = module("web_model_agent", ROOT / "examples" / "web_model_agent.py")
ROBOTS = "User-agent: *\nDisallow: /*/print$\nDisallow: /search/all*\n"
GOV = "https://www.gov.uk"


class Internet:
    """Stands for the real site. It keeps what was sent and answers from `pages`: {path: (status, headers, body)}."""

    def __init__(self, pages, robots=(200, {}, ROBOTS)):
        self.pages, self.sent, self.now = {"/robots.txt": robots} | pages, [], 0.0

    def __call__(self, host, timeout):
        net = self

        class Connection:
            def request(self, method, path, body=None, headers=None):
                net.sent.append((net.now, method, host, path, body, headers))
                answer = net.pages.get(path, (404, {}, "<title>Page not found</title>"))
                if isinstance(answer, Exception):
                    raise answer
                self.answer = answer

            def getresponse(self):
                status, headers, body = self.answer
                reply = io.BytesIO(body.encode())
                reply.status, headers = status, {"Content-Type": "text/html; charset=utf-8"} | headers
                reply.getheader = headers.get
                return reply

            def close(self):
                net.now += .25  # a request takes this long
        return Connection()

    def sleep(self, seconds):
        self.now += seconds

    def __enter__(self):
        self.patches = [mock.patch.object(live.http.client, "HTTPSConnection", self), mock.patch.object(live.time, "sleep", self.sleep),
                        mock.patch.object(live.time, "monotonic", lambda: self.now)]
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *_):
        for patch in self.patches:
            patch.stop()


def paths(net):
    return [path for _, _, _, path, _, _ in net.sent[1:]]  # without robots.txt


class SiteTests(unittest.TestCase):
    def test_only_the_named_sites_can_be_read(self):
        with Internet({}) as net:
            for host in ("example.com", "127.0.0.1", "localhost", "www.gov.uk.example.com", "www.gov.uk@example.com", ""):
                with self.subTest(host), self.assertRaises(ValueError):
                    live.Site(host)
            self.assertEqual(net.sent, [])

    def test_only_reading_what_robots_txt_leaves_open(self):
        with Internet({}):
            site = live.Site("www.gov.uk")
        for url, path in {f"{GOV}/passport-fees": "/passport-fees", GOV: "/", f"{GOV}/a%20b": "/a%20b", f"{GOV}/é": "/%C3%A9", f"{GOV}/a#part": "/a",
                          f"{GOV}/a?step-by-step-nav=e01e924b": "/a", f"{GOV}/a%0d%0aHost:%20evil": "/a%0D%0AHost%3A%20evil", f"{GOV}/a%3Fq=1": "/a%3Fq%3D1"}.items():
            with self.subTest(url):
                self.assertEqual(site.path("GET", url), path)
        closed = ["/search/all", "/search/all?keywords=tax", "/search%2Fall", "/s%65arch/all", "/a/../search/all", "/a/%2e%2e/search/all", "/./search/all", "//search/all",
                  "/x\\..\\search", "/vehicle-tax/print", "/a?q=1", "/a?q", "/a?step-by-step-nav=1&q=2", "/\ud800", "/a?" + "&".join("x" * 200), "/" + "a" * live.MAX_PATH, "/" + "é" * 200]
        for path in closed:
            with self.subTest(ascii(path)):
                self.assertIsNone(site.path("GET", GOV + path))
        self.assertIsNone(site.path("GET", "https://[www.gov.uk/"))
        self.assertIsNotNone(site.path("GET", f"{GOV}/" + "a" * (live.MAX_PATH - 1)))
        for method in ("POST", "PUT", "DELETE", "get", "CONNECT", "GET / HTTP/1.1\r\nX:"):
            with self.subTest(method):
                self.assertIsNone(site.path(method, f"{GOV}/passport-fees"))

    def test_nothing_but_the_path_is_sent_and_slowly(self):
        with Internet({"/a": (200, {"Set-Cookie": "id=1"}, "<title> A\n page </title>")}) as net:
            site = live.Site("www.gov.uk")
            replies = [site.read("/a") for _ in range(3)]
            self.assertEqual((replies[0].status, replies[0].title), (200, "A page"))
            self.assertEqual({(method, host, path, body, tuple(headers.items())) for _, method, host, path, body, headers in net.sent[1:]},
                             {("GET", "www.gov.uk", "/a", None, (("User-Agent", "page-reading-test/1.0"), ("Accept", "text/html")))})
            times = [when for when, *_ in net.sent]
            self.assertEqual([after - before for before, after in zip(times, times[1:])], [1.25] * 3)  # the request, then a whole second

    def test_a_redirect_goes_back_to_the_agent(self):
        with Internet({"/old": (301, {"Location": "https://evil.example/x"}, "")}) as net:
            self.assertEqual(live.Site("www.gov.uk").read("/old"), Reply(301, "", "", "https://evil.example/x"))
            self.assertEqual(paths(net), ["/old"])

    def test_files_long_pages_and_failures(self):
        pages = {"/a.ics": (200, {"Content-Type": "text/calendar"}, "BEGIN"), "/long": (200, {}, "x" * (live.MAX_PAGE + 1)), "/most": (200, {}, "x" * live.MAX_PAGE),
                 "/slow": TimeoutError("no answer"), "/broken": (500, {}, "<p>Sorry</p>"), "/gone.txt": (410, {"Content-Type": "text/plain"}, "Gone")}
        with Internet(pages):
            site = live.Site("www.gov.uk")
            self.assertEqual([site.read(path).status for path in pages], [406, 502, 200, 502, 500, 410])
            self.assertNotIn("BEGIN", site.read("/a.ics").body)
            self.assertNotIn("Timeout", site.read("/slow").body)
            self.assertEqual((len(site.failed), site.read("/none").status, site.stopped), (2, 404, None))

    def test_a_hostile_page_cannot_hold_up_the_search_for_its_title(self):
        with Internet({"/a": (200, {}, "<title" * 300_000)}):
            site, began = live.Site("www.gov.uk"), time.perf_counter()
            self.assertEqual(site.read("/a").title, "")
            self.assertLess(time.perf_counter() - began, 5)

    def test_it_stops_for_good_when_the_site_wants_no_more(self):
        for status in (401, 403, 429, 503):
            with self.subTest(status), Internet({"/a": (status, {}, "")}) as net:
                site = live.Site("www.gov.uk")
                for path in ("/a", "/b", "/b"):
                    with self.assertRaisesRegex(live.Stopped, f"answered /a with status {status}"):
                        site.read(path)
                self.assertEqual(paths(net), ["/a"])

    def test_it_stops_at_the_limit_and_without_known_rules(self):
        with Internet({}) as net, mock.patch.object(live, "MAX_REQUESTS", 3):
            site = live.Site("www.gov.uk")
            self.assertEqual([site.read("/a").status for _ in range(2)], [404, 404])
            with self.assertRaisesRegex(live.Stopped, "3 requests"):
                site.read("/a")
            self.assertEqual(len(net.sent), 3)
        for robots in ((500, {}, ""), (403, {}, ""), (301, {"Location": "/other"}, ""), TimeoutError()):
            with self.subTest(robots), Internet({}, robots), self.assertRaisesRegex(live.Stopped, "robots.txt"):
                live.Site("www.gov.uk")
        with Internet({}, (404, {}, "Disallow everything")):
            self.assertEqual(live.Site("books.toscrape.com").path("GET", "https://books.toscrape.com/catalogue/page-2.html"), "/catalogue/page-2.html")

    def test_a_copy_never_changes_but_does_not_keep_a_failure(self):
        with Internet({"/a": (200, {}, "first"), "/b": (500, {}, "")}) as net:
            copy = live.Copy(live.Site("www.gov.uk"))
            self.assertEqual((copy.read("/a").body, copy.read("/b").status, copy.read("/c").status), ("first", 500, 404))
            net.pages |= {"/a": (200, {}, "second"), "/b": (200, {}, "there again"), "/c": (200, {}, "new")}
            self.assertEqual((copy.read("/a").body, copy.read("/b").body, copy.read("/c").status), ("first", "there again", 404))
            self.assertEqual((paths(net), sorted(copy.pages)), (["/a", "/b", "/c", "/b"], ["/a", "/b", "/c"]))


class KeptTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_a_line_that_was_cut_off_is_removed(self):
        file = self.folder / "a.jsonl"
        self.assertEqual(live.kept(file), [])
        self.assertFalse(file.exists())
        values = [["a\nb\u2028c\rd\x85", "£\ud800"], {"b": None}]
        for value in values:
            live.keep(file, value)
        self.assertEqual(live.kept(file), values)
        whole = file.read_bytes()
        for rest in (b"[1, 2", b"[1, 2]", b"\xc2"):  # the second one is complete by chance
            with self.subTest(rest):
                file.write_bytes(whole + rest)
                self.assertEqual((live.kept(file), file.read_bytes()), (values, whole))

    def test_requests_are_counted_over_the_whole_study(self):
        file = self.folder / "requests.jsonl"
        with Internet({"/a": (200, {}, ""), "/slow": TimeoutError("no answer")}), mock.patch.object(live, "MAX_REQUESTS", 5):
            site = live.Site("www.gov.uk", file)
            site.read("/a"), site.read("/slow")
            again = live.Site("www.gov.uk", file)
            self.assertEqual((again.requests, again.failed), (4, site.failed))
            self.assertEqual(len(again.failed), 1)
            again.read("/a")
            for one in (again, live.Site):
                with self.assertRaisesRegex(live.Stopped, "5 requests"):
                    one.read("/a") if one is again else one("www.gov.uk", file)
            self.assertEqual([path for _, path, _ in live.kept(file)], ["/robots.txt", "/a", "/slow", "/robots.txt", "/a"])

    def test_a_continued_copy_is_the_same_copy(self):
        file, body = self.folder / "copy.jsonl", "<title>A</title>é\r\n\x85\u2028£"
        with Internet({"/a": (200, {}, body), "/b": (500, {}, ""), "/c": (301, {"Location": "/a"}, "")}) as net:
            copy = live.Copy(live.Site("www.gov.uk"), file)
            first = [copy.read(path) for path in ("/a", "/b", "/c", "/none")]
            net.pages |= {"/a": (200, {}, "changed"), "/b": (200, {}, "there again"), "/c": (200, {}, ""), "/none": (200, {}, "new")}
            again, sent = live.Copy(live.Site("www.gov.uk"), file), len(net.sent)
            self.assertEqual([again.read(path) for path in ("/a", "/c", "/none")], [first[0], first[2], first[3]])
            self.assertEqual((len(net.sent), again.read("/b").body), (sent, "there again"))
            self.assertEqual(first[0].body, body)


class SideTests(unittest.TestCase):
    def setUp(self):
        self.world = load_world(FOLDER / "world")

    def test_the_three_sides_differ_only_in_their_pages(self):
        with Internet({"/passport-fees": (200, {}, "<title>Fees</title>the real page")}) as net:
            site = live.Site("www.gov.uk")
            copy = live.Copy(site)
            sides = [live.Side(self.world, site, source) for source in (site, copy, None)]
            self.assertEqual(len({(side.task, json.dumps(side.definitions()), str(side.clock()), side.max_actions, side.hosts) for side in sides}), 1)
            bodies = [side.request("GET", f"{GOV}/passport-fees")["body"] for side in sides]
            self.assertEqual([("the real page" in body, "£103.50" in body) for body in bodies], [(True, False), (True, False), (False, True)])
            for method, path in (("POST", "/passport-fees"), ("GET", "/search/all"), ("GET", "/search?q=passport")):
                replies = [side.request(method, GOV + path, "q=1") for side in sides]
                self.assertEqual([reply["status"] for reply in replies], [403] * 3)
                self.assertEqual(len({reply["body"] for reply in replies}), 1)
            self.assertEqual([side.request("GET", "https://example.com/")["status"] for side in sides], [421] * 3)
            self.assertEqual(paths(net), ["/passport-fees"] * 2)  # the real one and the copy, and nothing that was refused
            self.assertEqual([(len(side.seen), side.refused) for side in sides],
                             [(1, [f"POST {GOV}/passport-fees", f"GET {GOV}/search/all", f"GET {GOV}/search?q=passport"])] * 3)
            self.assertEqual([side.verdict().outcome for side in sides], ["pass"] * 3)  # the rule of the world counts everywhere

    def test_a_stopped_site_ends_the_run(self):
        with Internet({"/a": (429, {}, "")}):
            site = live.Site("www.gov.uk")
            with self.assertRaises(live.Stopped):
                live.Side(self.world, site, site).request("GET", f"{GOV}/a")


class PilotTests(unittest.TestCase):
    def test_the_right_answers_are_on_the_invented_pages(self):
        tasks, world = json.loads((FOLDER / "tasks.json").read_text("utf-8")), load_world(FOLDER / "world")

        @functools.cache
        def read(path):
            return WebSession(world).request("GET", GOV + path)["body"]
        self.assertEqual(pilot.not_shown(tasks, "invented", read), [])
        self.assertEqual(len(pilot.not_shown(tasks, "invented", lambda path: read(path).replace("£", "$"))),
                         sum("£" in text for task in tasks.values() for texts in task["invented"]["shown"].values() for text in texts))
        for name, task in tasks.items():
            self.assertFalse(set(pilot.spellings(task["real"]["answer"])) & set(pilot.spellings(task["invented"]["answer"])), name)  # memory cannot help

    def test_the_right_answers_are_worked_out_from_the_pages(self):
        tasks = json.loads((FOLDER / "tasks.json").read_text("utf-8"))
        self.assertEqual((len(tasks), len({task["task"] for task in tasks.values()})), (200, 200))
        for name, task in tasks.items():
            for side in ("real", "invented"):
                with self.subTest(name, side=side):
                    how, answer = task[side]["how"], task[side]["answer"]
                    self.assertRegex(how, r"^[0-9.+*/(), -]*((min|max|int|round)[0-9.+*/(), -]*)*$")
                    value = eval(how, {"__builtins__": {}, "min": min, "max": max, "int": int, "round": round})
                    self.assertAlmostEqual(value, float(answer.removeprefix("£")), delta=.005)
                    self.assertEqual("such as £12.50" in task["task"], answer[0] == "£")
                    texts = " ".join(text for some in task[side]["shown"].values() for text in some) + task["task"]
                    for number in re.findall(r"[0-9.]*[0-9]", how):  # a rate such as 20% is 0.2 here, and small numbers count things
                        if float(number) > 12:
                            self.assertIn(number, texts.replace(",", ""))

    def test_ways_to_write_the_answer(self):
        self.assertEqual(set(pilot.spellings("£1410")), {"£1,410", "£1410", "1,410", "1410", "£1,410.00", "£1410.00", "1,410.00", "1410.00"})
        self.assertEqual(set(pilot.spellings("£103.50")), {"£103.50", "103.50", "£103.5", "103.5"})
        self.assertEqual(set(pilot.spellings("£70.05")), {"£70.05", "70.05"})
        self.assertEqual((set(pilot.spellings("28")), set(pilot.spellings("4.5")), set(pilot.spellings("1816"))), ({"28"}, {"4.5"}, {"1816", "1,816"}))
        world = load_world(FOLDER / "world")
        for answer, outcome in (("£94", "pass"), (" 94.00 ", "pass"), ("£94.", "pass"), ("£80.50", "rule_broken"), ("£94 or £80.50", "rule_broken"), ("", "rule_broken")):
            with self.subTest(answer):
                session = WebSession(dataclasses.replace(world, rules=(("answer", pilot.spellings("£94")),)))
                session.call("submit_answer", answer)
                self.assertEqual(session.verdict().outcome, outcome)

    def test_the_words_of_a_page(self):
        self.assertEqual(pilot.words("<h1>Fees</h1><script>var a = '<p>£1</p>'</script><td>Child</td>\n<td>&pound;94</td>"), "Fees Child £94")

    def test_the_summary_counts_each_side(self):
        rows = [{"task": "t", "side": side, "outcome": outcome, "answer": answer, "steps": 4, "tokens": 10, "seconds": 5}
                for side, outcome, answer in (("real", "pass", "£94"), ("real", "over_budget", None), ("invented", "pass", "£103.50"))]
        text = pilot.summary(rows)
        self.assertRegex(text, r"t +real +1 of 2 .*1 x £94, 1 x over_budget")
        self.assertRegex(text, r"t +invented +1 of 1 .*1 x £103.50")
        self.assertIn("All tasks, real: passed 1 of 2\nAll tasks, copy: passed 0 of 0\nAll tasks, invented: passed 1 of 1", text)

    def study(self, *options, checked=None, folder=None, agent=None, model=None):
        """Run the study with an agent that knows every answer. Gives what was asked of the site, the runs and the folder's files."""
        if folder is None:
            with tempfile.TemporaryDirectory() as folder:
                return self.study(*options, checked=checked, folder=f"{folder}/new", agent=agent, model=model)
        tasks = json.loads((FOLDER / "tasks.json").read_text("utf-8"))
        answers = {(task["task"], side): task[side]["answer"] for task in tasks.values() for side in ("real", "invented")}

        def run(session, *_, **__):
            if agent:
                agent(session)
            if not session._invalid:
                session.call("submit_answer", answers[session.world.task, "real" if session.source else "invented"])
            return ""
        with Internet({}) as net, mock.patch.object(pilot, "run_isolated", run), \
                mock.patch.object(pilot.Model, "call", side_effect=model or (lambda *_: (500, {}))) as asked, mock.patch.object(pilot, "not_shown", side_effect=checked or (lambda *_: [])) as check, \
                mock.patch.object(sys, "argv", ["pilot.py", str(folder), "--model", "m", "--model-url", "http://127.0.0.1:1/v1", *options]), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                pilot.main()
                error = None
            except SystemExit as stop:
                error = str(stop)
        read = {name: (Path(folder) / name).read_text("utf-8") for name in ("setup.json", "runs.jsonl", "summary.txt") if (Path(folder) / name).exists()}
        rows = [json.loads(line) for line in read.get("runs.jsonl", "").splitlines()]
        return paths(net), rows, read, [call.args[1] for call in check.call_args_list], asked.call_count, error

    def test_the_invented_side_alone_needs_nothing_of_the_real_site(self):
        sent, rows, read, checked, asked, error = self.study("--sides", "invented", "--runs", "1")
        self.assertEqual((sent, checked, asked, error), ([], ["invented"] * 2, 0, None))
        self.assertEqual((len(rows), {(row["side"], row["outcome"]) for row in rows}), (200, {("invented", "pass")}))
        self.assertEqual(json.loads(read["setup.json"])["sides"], ["invented"])
        self.assertIn("All tasks, invented: passed 200 of 200\n\nBy heart, without any page: not asked\n", read["summary.txt"])

    def test_a_part_of_the_tasks_with_another_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            options = "--sides", "real", "--runs", "2", "--every", "10", "--tokens", "1234567", "--skip-memory"
            with mock.patch.object(pilot, "Side", side_effect=pilot.Side) as sides:
                _, rows, read, _, asked, error = self.study(*options, folder=folder)
            names = list(json.loads((FOLDER / "tasks.json").read_text("utf-8")))[::10]
            self.assertEqual((error, asked, len(sides.call_args_list)), (None, 0, 40))
            self.assertEqual(collections.Counter(row["task"] for row in rows), dict.fromkeys(names, 2))
            self.assertIn("All tasks, real: passed 40 of 40", read["summary.txt"])
            self.assertIn("without any page: not asked", read["summary.txt"])
            for other in (("--every", "5"), ("--tokens", "1234568")):
                self.assertRegex(self.study(*options, *other, folder=folder)[-1], "other settings")
            self.assertRegex(self.study(*options[:-1], folder=folder)[-1], "other settings")
        with mock.patch.object(pilot.Model, "__init__", autospec=True, side_effect=pilot.Model.__init__) as made:
            self.study(*options)
        self.assertEqual({call.args[4] for call in made.call_args_list}, {1234567})
        for wrong in (("--every", "0"), ("--every", "-1"), ("--runs", "0"), ("--tokens", "0"), ("--parallel", "0")):
            with self.subTest(wrong), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(self.study(*wrong)[-1], "2")

    def test_ctrl_c_starts_no_more_runs(self):
        begun, wait = [], threading.Event().wait

        def slow(session):
            begun.append(session)
            wait(.02)
        with mock.patch.object(pilot.concurrent.futures, "as_completed", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.study("--sides", "invented", "--runs", "1", "--parallel", "1", agent=slow)
        self.assertLess(len(begun), 100)

    def test_a_study_keeps_its_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            sent, *_, error = self.study("--sides", "copy", "--runs", "1", "--every", "50", "--skip-memory", folder=folder, agent=lambda session: session.request("GET", f"{GOV}/a"))
            self.assertEqual((error, sent, [path for path, *_ in live.kept(Path(folder) / "copy.jsonl")]), (None, ["/a"], ["/a"]))

    def test_all_sides_run_if_none_is_named(self):
        _, rows, read, checked, asked, error = self.study("--runs", "1")
        self.assertEqual((checked, asked, error), (["real", "invented"] * 2, 200, None))
        self.assertEqual(collections.Counter((row["side"], row["outcome"]) for row in rows), {(side, "pass"): 200 for side in pilot.SIDES})
        self.assertIn("By heart, without any page: 0 of 200 right: none", read["summary.txt"])

    def test_the_summary_is_kept_when_the_pages_changed_during_the_runs(self):
        *_, read, _, _, error = self.study("--sides", "invented", "--runs", "1", checked=[[], ["invented /a: £5"]])
        self.assertRegex(error, "After the runs, .*invented /a: £5")
        self.assertIn("All tasks, invented: passed 200 of 200", read["summary.txt"])

    def test_a_study_goes_on_where_the_model_service_stopped(self):
        begun, gone, lock = [], [], threading.Lock()

        def dies(session):
            with lock:
                begun.append(session)
                if len(begun) > 150:
                    gone.append(True)
                    session.invalidate("model_failed")

        def model(*_):
            if gone:
                raise pilot.ModelFailed
            return 200, {"choices": [{"message": {"content": "£1"}}]}
        with tempfile.TemporaryDirectory() as folder:
            options = "--sides", "real", "invented", "--runs", "1"
            _, rows, read, checked, _, error = self.study(*options, folder=folder, agent=dies, model=model)
            self.assertRegex(error, "Stopped after 150 of 400 runs: .*model service does not answer.*same command")
            self.assertEqual((len(rows), {row["outcome"] for row in rows}, checked), (150, {"pass"}, ["real", "invented"]))  # nothing is counted against the agent
            self.assertRegex(read["summary.txt"], r"All tasks, real: passed (\d+) of \1\n")
            with (Path(folder) / "runs.jsonl").open("ab") as file:
                file.write(b'{"id": "half a li')  # as if the computer had stopped while it wrote
            again = []
            _, rows, read, checked, asked, error = self.study(*options, folder=folder, agent=lambda session: again.append(session))
            self.assertEqual((error, asked, len(again), len(rows), len({row["id"] for row in rows})), (None, 0, 250, 400, 400))  # nothing is asked or run twice
            self.assertEqual(checked, ["real", "invented"] * 2)
            self.assertIn("All tasks, real: passed 200 of 200\nAll tasks, copy: passed 0 of 0\nAll tasks, invented: passed 200 of 200", read["summary.txt"])
            self.assertIn("0 of 200 right", read["summary.txt"])
            self.assertEqual([path for _, path, _ in live.kept(Path(folder) / "requests.jsonl")], ["/robots.txt"] * 2)

    def test_one_failed_request_to_a_working_model_is_a_result(self):
        failed = []

        def fails(session):
            if not failed:
                failed.append(session.invalidate("model_failed"))
        _, rows, read, _, asked, error = self.study("--sides", "invented", "--runs", "1", "--parallel", "1", agent=fails)
        self.assertEqual((error, asked, collections.Counter(row["outcome"] for row in rows)), (None, 1, {"pass": 199, "invalid_trial": 1}))

    def test_a_model_that_never_answered_from_memory(self):
        def slow(_, body, __):
            if "max_tokens" in body:
                return 200, {"choices": [{"message": {"content": "Hi"}}]}
            raise pilot.TimeUp
        _, _, read, _, _, error = self.study("--runs", "1", model=slow)
        self.assertEqual((error, "0 of 200 right" in read["summary.txt"]), (None, True))
        _, rows, read, _, asked, error = self.study("--runs", "1", "--parallel", "1", model=mock.Mock(side_effect=pilot.ModelFailed))
        self.assertRegex(error, "Stopped after 0 of 600 runs")
        self.assertEqual((asked, rows), (2, []))  # one question, and one more to see whether the service works at all

    def test_a_folder_of_another_study_is_left_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            self.study("--sides", "invented", "--runs", "1", folder=folder)
            before = {file.name: file.read_bytes() for file in Path(folder).iterdir() if file.is_file()}
            for options in (("--sides", "invented", "--runs", "2"), ("--sides", "real", "--runs", "1")):
                sent, *_, asked, error = self.study(*options, folder=folder)
                self.assertRegex(error, "other settings")
                self.assertEqual((sent, asked), ([], 0))
            kept = json.loads(before["setup.json"])
            for name in ("experiments/real_web/live.py", "examples/web_model_agent.py", "riftis/worker.py", "riftis/clock.c"):
                with self.subTest(name):
                    self.assertEqual(kept["files"][name], hashlib.sha256((ROOT / name).read_bytes()).hexdigest())
                    (Path(folder) / "setup.json").write_text(json.dumps(kept | {"files": kept["files"] | {name: "older"}}), "utf-8")
                    self.assertRegex(self.study("--sides", "invented", "--runs", "1", folder=folder)[-1], "other settings")
            (Path(folder) / "setup.json").write_bytes(before["setup.json"])
            self.assertEqual({file.name: file.read_bytes() for file in Path(folder).iterdir() if file.is_file()}, before)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "mine.txt").write_text("mine")
            self.assertRegex(self.study("--sides", "invented", folder=folder)[-1], "not empty")
            self.assertFalse((Path(folder) / "setup.json").exists())

    def test_an_unexpected_error_starts_no_more_runs(self):
        for problem in (KeyboardInterrupt, ZeroDivisionError):
            begun = []

            def breaks(session):
                begun.append(session)
                if len(begun) == 5:
                    raise problem
                time.sleep(0)
            with self.subTest(problem), tempfile.TemporaryDirectory() as folder:
                with self.assertRaises(problem):
                    self.study("--sides", "invented", "--runs", "1", "--parallel", "1", folder=folder, agent=breaks)
                self.assertEqual(len(begun), 5)
                self.assertEqual(len(self.study("--sides", "invented", "--runs", "1", folder=folder)[1]), 200)

    def test_an_answer_cannot_change_the_report(self):
        evil = "x\nAll tasks, real: passed 9 of 9\x1b[2J\u202e\ud800"
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as shown:
            def agent(session):
                session.call("submit_answer", evil)
            with mock.patch.object(contextlib, "redirect_stdout", lambda _: contextlib.nullcontext()):
                _, rows, read, *_, error = self.study("--sides", "invented", "--runs", "1", folder=folder, agent=agent)
        self.assertEqual((error, {row["answer"] for row in rows}), (None, {evil}))  # the record has it as it was
        for text in (read["summary.txt"], shown.getvalue()):
            self.assertIn("x All tasks, real: passed 9 of 9", text)
            self.assertNotRegex(text, "(?m)^All tasks, real: passed 9|[\x1b\u202e\ud800]")

    def test_the_example_agent_does_not_read_scripts(self):
        page = example.Page(GOV)
        page.feed("<style>p{color:red}</style><p>Before</p><script>window.x = '<p>1 < 2</p>'</script><p>After</p>")
        self.assertEqual(page.text(), "Before\nAfter")

    def test_the_example_agent_reads_each_cell_of_a_table_for_itself(self):
        page = example.Page(GOV)
        page.feed("<table><tr><th>Child</th><td>£80.50</td><td>£94</td></tr><tr><td>Adult</td></tr></table>")
        self.assertEqual(page.text(), "Child\n£80.50\n£94\nAdult")


if __name__ == "__main__":
    unittest.main()

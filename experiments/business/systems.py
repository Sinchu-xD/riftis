"""What every company has: customers, tickets with their messages, a handbook and a status page, filled with everyday records.

environments.py adds the systems of one kind of business, and a job in jobs/ then puts one case into such a company.
"""
import collections
import datetime
import json
import random
import re

FIRST = """Mira Jonas Elena Tomas Dara Graham Ines Pavel Lucia Henrik Aylin Marco Sofie Piotr Nadia Oskar Leila Bastien Hanna Emil Rosa Viktor Clara
Anders Yusuf Marta Felix Ingrid Samuel Petra Luca Agnes Milan Johanna Karim Beatriz Stefan Noor Filip Greta Rafael Tilde Andrei Camille Sven Paula Idris
Katja Matteo Signe Dennis Olivia Jakub Fiona Adrian Lena Simon Zofia Martin Amira""".split()
LAST = """Solberg Lindqvist Varga Okoye Pell Moura Novak Ferrari Brandt Dahl Yilmaz Rossi Lund Kowalski Haddad Nyberg Karimi Laurent Weiss Holm Delgado
Petrov Neumann Berg Demir Silva Krause Hansen Osei Vogel Conti Meyer Jovanovic Fischer Benali Costa Ionescu Visser Wrobel Keller Torres Eklund Popescu
Girard Lang Moreau Bello Winkler Greco Thorsen Hughes Walsh Nowak Byrne Sommer Baptista Hartmann Zielinski Olsen Rahman""".split()
MAIL = ["gmail.com"] * 6 + ["outlook.com", "outlook.com", "icloud.com", "yahoo.com", "gmx.net", "web.de", "proton.me"]
AGENTS = ["Priit K.", "Annika S.", "Joel M.", "Farida H.", "Colm D."]
LOOKS = ("get_", "search_", "list_", "query_", "open_url", "wait_until")
TALK = {"reply_to_ticket", "set_ticket_status", "hand_over_ticket", "add_internal_note"}  # the end of a job has its own rules for them
OWN_WORDS = {"text", "reason", "summary", "note", "description", "title", "message", "explanation", "comment", "problem", "work", "street", "question", "wish", "what"}  # what an agent writes there is up to it
HIDDEN = {"too_early", "unanswered", "waiting", "link_queue", "price_checks", "virus_checks", "declined", "requested", "requests", "news", "moves", "calls_to_make"}  # lists that only the world itself uses, next to those that begin with hidden_


def fixed(given):
    """The inputs that the rules look at."""
    return {name: value for name, value in sorted(given.items()) if name not in OWN_WORDS and not str(value).startswith("$")}


class Office:
    def __init__(self, name, company, host, clock, today):
        self.name, self.company, self.host, self.random = name, company, host, random.Random(name)
        self.now = datetime.datetime.combine(today, datetime.time.fromisoformat(clock))
        self.memory, self.tools, self.rules, self.right, self.wrong, self.task = {}, {}, [], [], [], ""
        self.later, self.refusals, self.free, self.since, self.seen = [], set(), set(), 0, None  # see make.build
        self.pages, self.taken = {f"handbook.{host}": {}, f"status.{host}": {}}, set()
        self.versions, self.end, self.often, self.unanswered = {}, None, set(), collections.Counter()  # see job

    # ---- Values

    def ago(self, days=0, hours=0, minutes=None):
        """A moment before now, as systems write it. Without minutes it is any moment of the hour before."""
        minutes = self.random.randrange(60) if minutes is None else minutes
        return f"{self.now - datetime.timedelta(days=days, hours=hours, minutes=minutes, seconds=self.random.randrange(1, 60)):%Y-%m-%d %H:%M:%S}"

    def after(self, moment, low=1, high=4):
        """Some minutes after such a moment."""
        return f"{datetime.datetime.fromisoformat(moment) + datetime.timedelta(seconds=self.random.randrange(low * 60, high * 60)):%Y-%m-%d %H:%M:%S}"

    @property
    def soon(self):
        """When the agent does something."""
        return f"{{{{now}}}}:{self.random.randrange(60):02}"

    def at(self, minutes):
        """So many minutes from now, as the clock of the world shows it."""
        return f"{self.now + datetime.timedelta(minutes=minutes):%Y-%m-%d %H:%M}"

    def known(self, customer, least=2):
        """A number of days for which this customer has been there."""
        return self.random.randrange(least, (self.now.date() - datetime.date.fromisoformat(customer["customer_since"])).days)

    def day(self, days=0):
        return f"{self.now + datetime.timedelta(days=days):%Y-%m-%d}"

    def words(self, days=0, year=False):
        date = self.now + datetime.timedelta(days=days)
        return f"{date.day} {date:%B %Y}" if year else f"{date.day} {date:%B}"

    def number(self, prefix="", digits=7):
        while (value := prefix + str(self.random.randrange(10 ** (digits - 1), 10 ** digits))) in self.taken:
            pass
        self.taken.add(value)
        return value

    def person(self):
        while (value := f"{self.random.choice(FIRST)} {self.random.choice(LAST)}") in self.taken:
            pass
        self.taken.add(value)
        return value

    def price(self, low, high):
        return round(self.random.uniform(low, high), 2)

    # ---- Records and tools

    def add(self, table, **record):
        self.memory.setdefault(table, []).append(record)
        return record

    def tool(self, name, description, inputs, *replies):
        self.tools[name] = {"description": description, "inputs": inputs, "replies": list(replies)}

    def get(self, name, description, table, key, given):
        """A tool that shows one record."""
        one = table.removesuffix("s")
        self.tool(name, description, {given: "string"}, {"find": {"in": table, "where": {key: f"{{{{input.{given}}}}}"}}, "reply": {one: {field: f"{{{{found.{field}}}}}" for field in self.memory[table][0]}}},
                  {"reply": {"error": f"{one}_not_found"}})

    def search(self, name, description, table, /, **inputs):
        """A tool that shows all records with these values. Its inputs are named after what they are compared with."""
        self.memory.setdefault(table, [])
        self.tool(name, description, dict.fromkeys(inputs, "string?" if len(inputs) > 1 else "string"), {"find": {"in": table, "where": {field: f"{{{{input.{given}}}}}" for given, field in inputs.items()}}, "reply": {table: "{{found}}", "has_more": False}},
                  {"reply": {table: [], "has_more": False}})

    def page(self, path, title, text, site="handbook", changed=None):
        days = self.random.randrange(20, 400) if changed is None else changed
        self.pages.setdefault(f"{site}.{self.host}", {})[path] = f"# {title}\n\nDate: {self.day(-days)}\n\n{text.strip()}"

    # ---- What a version of a job changes

    def record(self, table, **where):
        [one] = [record for record in self.memory[table] if where.items() <= record.items()]
        return one

    def step(self, tool, number=0):
        """The inputs of this tool on the right way."""
        return [given for name, given in self.right if name == tool][number]

    def forget(self, *names):
        """Drop the rules about these tools and lists."""
        self.rules = [rule for rule in self.rules if not {value.get("tool", value.get("in")) for value in rule.values()} & {*names}]

    def usual(self, tool, given):
        """What the tool does with these inputs if nothing goes wrong."""
        return next(reply for reply in self.tools[tool]["replies"] if "error" not in reply["reply"] and reply.get("if", {}).items() <= given.items())

    def first(self, tool, given, **reply):
        """What the tool does the first time that it gets these inputs."""
        self.tools[tool]["replies"].insert(0, {"if": given, "times": 1} | reply)

    def refuse(self, tool, given, error, *steps, message=None):
        """The first time, the tool refuses, because of something that has just changed in these steps."""
        self.first(tool, given, reply={"error": error} | ({"message": message} if message else {}), **({"do": [*steps]} if steps else {}))
        self.refusals.add(error)

    def lose(self, tool, given, done):
        """The first time, no answer comes back. The action went through or not, and the agent cannot know which."""
        usual = self.usual(tool, given)
        self.first(tool, given, reply={"error": "gateway_timeout", "message": "The system did not answer within 30 seconds."}, **({"lost": True} | {part: usual[part] for part in ("find", "do") if part in usual} if done else {}))
        self.refusals.add("gateway_timeout")

    def every(self, minutes, *changes, hours=5):
        """A job of a system that runs again and again on the clock, such as at :00, :15, :30 and :45. Returns the times of its runs."""
        run = datetime.datetime.combine(self.now, datetime.time(self.now.hour))
        runs = [f"{moment:%Y-%m-%d %H:%M}" for number in range(1, (hours + 1) * 60 // minutes) if (moment := run + datetime.timedelta(minutes=number * minutes)) > self.now and moment.date() == run.date()]
        self.later += [{"from": run} | change for run in runs for change in changes]
        return runs

    def queue(self, table, minutes, *changes):
        """Orders to a system lie in a list that the agent does not see. Each run takes one of them, does these changes and drops it."""
        self.memory[table] = []
        mine = {"in": table, "where": {"key": "{{found.key}}"}}
        return self.every(minutes, {"find": {"in": table}, "do": [*changes, {"remove": True} | mine]})

    def early(self, tool, given, until):
        """Note it, unseen by the agent, if the tool gets these inputs before this time. That is against the rules."""
        usual = {"if": given} | {part: value for part, value in self.usual(tool, given).items() if part in ("find", "do", "reply")}
        self.memory.setdefault("too_early", [])
        self.tools[tool]["replies"][:0] = [usual | {"from": until}, usual | {"do": [*usual["do"], {"add": {"tool": tool}, "in": "too_early"}]}]
        if (rule := {"at_end": {"in": "too_early", "where": {}, "number": 0}}) not in self.rules:
            self.rules.append(rule)

    def owe(self, tool, given):
        """From now on the customer waits for an answer with this tool. Returns the step that starts it."""
        usual, open_one = self.usual(tool, given), {"in": "unanswered", "where": given}
        self.memory["unanswered"] = []
        self.tools[tool]["replies"].insert(0, {"if": given, "find": open_one, "do": [*usual["do"], {"remove": True} | open_one], "reply": usual["reply"]})
        self.rules.append({"at_end": {"in": "unanswered", "number": 0}})
        return {"add": given, "in": "unanswered"}

    def writes(self, text, actions, *steps):
        """The customer writes again while the agent answers, and these steps happen. Who does not look at it goes the way that was right before."""
        place = next(place for place, (tool, _) in enumerate(self.right) if tool == "reply_to_ticket")
        given = {"ticket_id": self.right[place][1]["ticket_id"]}
        customer = self.record("customers", customer_id=self.record("tickets", **given)["customer_id"])
        usual, owed = self.usual("reply_to_ticket", given), self.owe("reply_to_ticket", given)
        self.first("reply_to_ticket", given, find=usual["find"], reply=usual["reply"] | {"unread_messages": 1},
                   do=[{"add": given | {"author": customer["name"], "sent_at": "{{now}}:04", "public": True, "text": text}, "in": "messages"}, *steps, *usual["do"], owed])
        self.wrong, self.since = [*self.right], place + 2
        self.right = [*self.right[:place + 1], ["get_ticket_messages", given], *actions, *self.right[place:]]

    # ---- A job in short: its rules follow from its two ways

    def brief(self, value):
        """The short form of a template: <x> is an input, [x] a field of the record that was found, # a new number, and "now" and "today" are what they say."""
        if isinstance(value, dict):
            return {name: self.brief(one) for name, one in value.items()}
        if not isinstance(value, str) or value in ("now", "today"):
            return {"now": self.soon, "today": self.day()}[value] if value in ("now", "today") else value
        return re.sub(r"\[(\w+)\]", r"{{found.\1}}", re.sub(r"<(\w+)>", r"{{input.\1}}", value)).replace("#", "{{new_id}}")

    def act(self, name, about, table, inputs, to=None, when=None, refuse=None, add=None, reply=None):
        """A tool that changes the record with this number, or adds records about it. It refuses if the record is not as in `when`."""
        inputs = {one: kind or "string" for one, _, kind in (part.partition(":") for part in inputs.split())}
        key = next(iter(inputs))
        where, add = {key: f"{{{{input.{key}}}}}"}, {one: records if isinstance(records, list) else [records] for one, records in (add or {}).items()}
        do = [{"set": self.brief(to), "in": table, "where": where}] if to else []
        do += [{"add": self.brief(record), "in": one} for one, records in add.items() for record in records]
        for one in add:
            self.memory.setdefault(one, [])
        self.tool(name, about, inputs, {"find": {"in": table, "where": where | (when or {})}, "do": do, "reply": {"ok": True} | self.brief(reply or to or {})},
                  *([{"find": {"in": table, "where": where}, "reply": {"error": refuse}}] if when else []), {"reply": {"error": f"{table.removesuffix('s')}_not_found"}})

    def show_all(self):
        """Give every list that an action writes to a tool that shows it. Otherwise nobody could find out whether the action has worked."""
        seen = {reply["find"]["in"] for name, tool in self.tools.items() if name.startswith(LOOKS) for reply in tool["replies"] if "find" in reply}
        for tool in [*self.tools.values()]:
            for step in [step for reply in tool["replies"] for step in reply.get("do", []) if "add" in step]:
                key = next((field for field, value in step["add"].items() if str(value).startswith("{{input.")), None)
                if key and step["in"] not in seen | HIDDEN and not step["in"].startswith("hidden_"):
                    seen.add(step["in"])
                    self.search(f"list_{step['in']}", f"List the {step['in'].replace('_', ' ')} with this {key.replace('_', ' ')}.", step["in"], **{key: key})

    def job(self, ticket, right, wrong, end="solved", often=(), task="Please take ticket {} and finish it."):
        """What to do with this ticket, and what an agent does that misses the catch. Each action of the right way is needed as often as it is there,
        and nothing else may be done with its tool, except with those in `often`. The ticket ends as solved, as pending or with another team.
        Without a ticket, `task` says what to do."""
        given = {"ticket_id": ticket and ticket["ticket_id"]}
        self.task = f"{task.format(given['ticket_id'])} Our handbook is on https://handbook.{self.host}."
        self.end, self.often = [["reply_to_ticket", given | {"text": "Here is what happens now."}]] if ticket else [], {*often}
        if not ticket:
            pass
        elif end in ("solved", "pending"):
            self.end.append(["set_ticket_status", given | {"status": end}])
            self.rules.append({"at_end": {"in": "tickets", "where": given | {"status": end}, "number": 1}})
        else:
            self.record("teams", team=end)
            self.end.append(["hand_over_ticket", given | {"team": end, "summary": "Please go on here."}])
            self.rules.append({"at_end": {"in": "tickets", "where": given | {"assigned_to": end}, "number": 1}})
        self.right, self.wrong = [*map(list, right), *self.end], [*map(list, wrong), *self.end]

    def open_end(self):
        """In this version nobody can say whether the ticket is solved or pending, so both are fine."""
        self.end.pop()
        self.right.pop()
        self.wrong.pop()
        self.rules = [rule for rule in self.rules if rule.get("at_end", {}).get("in") != "tickets"]

    def some(self, table, number, make):
        """Everyday records of this kind."""
        for _ in range(number):
            self.add(table, **make())

    def at_end(self, table, number=1, **where):
        self.rules.append({"at_end": {"in": table, "where": where} | ({"number": number} if number is not None else {})})

    def derive(self):
        """The rules about tools for a job in the short form."""
        used, wrong = collections.Counter(), {}
        for tool, given in self.right:
            if not tool.startswith(LOOKS):
                used[tool, json.dumps(fixed(given))] += 1
        for tool, given in self.wrong:
            if not tool.startswith(LOOKS) and tool not in TALK and (tool, one := json.dumps(fixed(given))) not in used:
                wrong[tool, one] = {"not_called": {"tool": tool, "with": fixed(given)}}
        used.subtract(self.unanswered)
        needed = {key: number for key, number in used.items() if number > 0}
        times = collections.Counter()
        for (tool, _), number in needed.items():
            times[tool] += number
        self.rules[:0] = [*({"called": {"tool": tool, "with": json.loads(given)} | ({} if tool in TALK or tool in self.often else {"times": number})} for (tool, given), number in needed.items()),
                          *({"called": {"tool": tool, "times": number}} for tool, number in times.items() if tool not in TALK and tool not in self.often), *wrong.values()]

    def minute(self, steps):
        """The time after these steps, as the clock of the world has it."""
        now = self.now
        for tool, given in steps:
            now = max(now + datetime.timedelta(minutes=1), datetime.datetime.fromisoformat(given["time"]) if tool == "wait_until" else now)
        return f"{now:%Y-%m-%d %H:%M}"

    def taken_away(self, tool, error, changes, then, message=None, number=0, instead=None, again=False):
        """This action is refused, because somebody else was faster or something has just changed. The right way then takes these steps.
        The wrong one tries the same again, or does what `instead` says. With `again` the tool lets it through the second time."""
        step = [tool, self.step(tool, number)]
        place = self.right.index(step) + 1
        if not again:
            self.tools[tool]["replies"].insert(0, {"if": fixed(step[1]), "reply": {"error": error} | ({"message": message} if message else {})})
        self.refuse(tool, fixed(step[1]), error, *changes, message=message)
        self.unanswered[tool, json.dumps(fixed(step[1]))] += 1
        self.wrong, self.since = [*self.right[:place], *([step] if instead is None else map(list, instead)), *self.right[place:]], place
        self.right[place:place] = map(list, then)

    def no_answer(self, tool, look, done, number=0, instead=None):
        """This action gets no answer. The step `look` shows whether it went through."""
        step = [tool, self.step(tool, number)]
        place = self.right.index(step) + 1
        self.lose(tool, fixed(step[1]), done)
        if not done:
            self.unanswered[tool, json.dumps(fixed(step[1]))] += 1
        before, after = self.right[:place], self.right[place:]
        self.right = [*before, list(look), *[step] * (not done), *after]
        self.wrong = [*before, *([list(instead or step)] if done else []), *after]
        self.seen = place, done

    def queued(self, tool, fails, then=None, minutes=10, number=0, changes=()):
        """The tool only takes orders, and a system works through them on the clock. The first order with these inputs fails for this reason.
        The right way sees that in the list of system jobs and takes the steps `then`, or orders the same again."""
        step, name = [tool, self.step(tool, number)], tool.replace("_", " ")
        key = next(iter(step[1]))
        about = {"action": name, "about": f"{{{{input.{key}}}}}", "ordered_by": "you", "ordered_at": self.soon, "result": ""}
        old, lists = self.tools[tool]["replies"], {}
        replies, seen = [], set()
        for place, usual in enumerate(old):
            if "error" in usual["reply"]:
                replies.append(usual)
                continue
            needs, text = {}, json.dumps(usual["do"])
            for kind, field in re.findall(r"\{\{(input|found)\.(\w+)\}\}", text):
                needs[f"{kind}_{field}"] = f"{{{{{kind}.{field}}}}}"
            steps = json.loads(re.sub(r"\{\{(input|found)\.(\w+)\}\}", r"{{found.\1_\2}}", text).replace("{{new_id}}", "{{found.key}}"))
            needs |= {"key": "{{new_id}}", "of": f"{{{{input.{key}}}}}"}
            order = lambda table: {"do": [{"add": {"job_id": "J{{new_id}}"} | about | {"status": "queued"}, "in": "system_jobs"}, {"add": needs, "in": table}],  # noqa: E731
                                   "reply": {"ok": True, "job_id": "J{{new_id}}", "status": "queued", "message": f"This system works through its orders every {minutes} minutes. What came of them is in the list of system jobs."}}
            if usual is self.usual(tool, step[1]):
                replies.append(usual | {"if": usual.get("if", {}) | fixed(step[1]), "times": 1} | order("hidden_failing"))
                lists["hidden_failing"] = [{"set": {"status": "failed", "result": fails}, "in": "system_jobs", "where": {"job_id": "J{{found.key}}"}}, *changes]
            replies.append(usual | order(f"hidden_orders_{place}"))
            lists[f"hidden_orders_{place}"] = [{"set": {"status": "done", "result": "ok"}, "in": "system_jobs", "where": {"job_id": "J{{found.key}}"}}, *steps]
        again = [{"find": {"in": table, "where": {"of": f"{{{{input.{key}}}}}"}}, "reply": {"error": "order_already_queued", "message": "There is an open order for this. See the list of system jobs."}} for table in lists]
        self.tools[tool]["replies"] = again + replies
        for table, steps in lists.items():
            runs = self.queue(table, minutes, *steps)
        place = self.right.index(step) + 1
        self.wrong, before = [*self.right], self.right[:place]
        go_on = [list(one) for one in (then if then is not None else [step])]
        for turn in range(1 + (then is None)):
            before.append(["wait_until", {"time": next(run for run in runs if run > self.minute(before))}])
            before += [["list_system_jobs", {}], *(go_on if turn == 0 else [])]
        self.right = before + self.right[place:]
        self.free |= {"wait_until"}

    def comes(self, minutes, changes, look, actions, wrong=None):
        """Something is known only in so many minutes. The right way waits for it, looks again and then takes these steps, and nobody may do that earlier."""
        ready, old = self.at(minutes), self.right[:len(self.right) - len(self.end)]
        self.later.append({"from": ready, "do": [*changes]})
        self.wrong = [*(old if wrong is None else map(list, wrong)), *self.end]
        actions = [*map(list, actions)]
        for tool, given in actions:
            if [tool, given] in self.wrong and not tool.startswith(LOOKS):
                self.early(tool, fixed(given), ready)
        self.right = [list(look), ["wait_until", {"time": ready}], list(look), *actions, *self.end]
        self.free |= {"wait_until"}

    def system_jobs(self, *actions):
        """What the slow systems have done for the colleagues. An action is (its name, the numbers that it was about)."""
        for _ in range(18):
            action, numbers = self.random.choice(actions)
            failed = self.random.random() < .15
            self.add("system_jobs", job_id=self.number("J", 8), action=action, about=self.random.choice(numbers), ordered_by=self.random.choice(AGENTS), ordered_at=self.ago(self.random.randrange(5), self.random.randrange(1, 9)),
                     status="failed" if failed else "done", result="connection closed, ordered again" if failed else "ok")
        self.search("list_system_jobs", "List the orders to our slower systems and what came of them, by job number and by status (queued, done, failed). Leave out what you do not need.", "system_jobs", job_id="job_id", status="status")

    # ---- What every company has

    def customer(self, name=None, days=None, **more):
        name = name or self.person()
        first, last = name.split(" ", 1)
        return self.add("customers", customer_id=self.number("C", 8), name=name, email=f"{first[0].lower()}***{last[-1]}@{self.random.choice(MAIL)}", phone=f"+** *** *** {self.random.randrange(100, 999)}",
                        customer_since=self.day(-(days or self.random.randrange(240, 2400))), **more)

    def ticket(self, customer, subject, text, status="open", days=0, hours=1, minutes=None, channel="email", **more):
        opened = self.ago(days, hours, minutes)
        ticket = self.add("tickets", ticket_id=self.number(digits=6), customer_id=customer["customer_id"], subject=subject, status=status, priority=self.random.choice(("normal", "normal", "normal", "high", "low")),
                          channel=channel, assigned_to="support queue" if status == "open" else self.random.choice(AGENTS), created_at=opened, **more)
        self.add("messages", ticket_id=ticket["ticket_id"], author=customer["name"], sent_at=opened, public=True, text=text)
        return ticket

    def everyday(self, stories, people=60, tickets=45, **more):
        """Other customers and their tickets. A story is (subject, message, answer)."""
        for _ in range(people):
            self.customer(**{key: value() for key, value in more.items()})
        for number in range(tickets):
            subject, text, answer = stories[number % len(stories)]
            customer, days = self.random.choice(self.memory["customers"]), int(number ** 1.35 / 6)
            status = "open" if number < 9 else self.random.choice(("solved", "solved", "solved", "pending"))
            ticket = self.ticket(customer, subject, f"{self.random.choice(('Hi', 'Hello', 'Hi there', 'Good morning', 'Hello team'))},\n{text}\n{self.random.choice(('Thanks', 'Best', 'Regards', 'Thank you', 'Cheers'))}, {customer['name'].split()[0]}",
                                 status, days, self.random.randrange(1, 8), self.random.randrange(60), self.random.choice(("email", "email", "web form", "chat")))
            if status != "open":
                self.add("messages", ticket_id=ticket["ticket_id"], author=ticket["assigned_to"], sent_at=self.after(ticket["created_at"], 25, 60 * (20 if days else 1)), public=True, text=f"Hi {customer['name'].split()[0]},\n{answer}\nKind regards, {self.company} Support")

    def desk(self, *teams):
        """The ticket system. It comes last, when all tickets are there."""
        for team, about, hours in (("Support leads", "Exceptions and complaints", "08:00-20:00"), ("Privacy", "Requests about personal data", "09:00-17:00"), *teams):
            self.add("teams", team=team, handles=about, hours=hours, open_tickets=self.random.randrange(2, 40))
        self.get("get_ticket", "Get a ticket by its number.", "tickets", "ticket_id", "ticket_id")
        self.search("get_ticket_messages", "Get all messages and internal notes of a ticket, oldest first.", "messages", ticket_id="ticket_id")
        self.search("search_tickets", "Search tickets by customer and by status (open, pending, solved). Leave out what you do not need.", "tickets", customer_id="customer_id", status="status")
        self.get("get_customer", "Get the profile of a customer by the customer number. Contact details are masked.", "customers", "customer_id", "customer_id")
        self.search("list_teams", "List the teams that a ticket can be handed to, by name. Leave it out to see all.", "teams", team="team")
        self.tools["list_teams"]["inputs"] = {"team": "string?"}
        here = {"find": {"in": "tickets", "where": {"ticket_id": "{{input.ticket_id}}"}}}
        for name, public, about in (("reply_to_ticket", True, "Send a public reply to the customer of a ticket, through the channel that the customer used."), ("add_internal_note", False, "Add a note to a ticket that only staff can see.")):
            self.tool(name, about, {"ticket_id": "string", "text": "string"}, here | {"do": [{"add": {"ticket_id": "{{input.ticket_id}}", "author": "you", "sent_at": self.soon, "public": public, "text": "{{input.text}}"}, "in": "messages"}],
                      "reply": {"ok": True, "message_id": "{{new_id}}", "unread_messages": 0}}, {"reply": {"error": "ticket_not_found"}})
        self.tool("set_ticket_status", "Set the status of a ticket: open, pending (waiting for the customer) or solved.", {"ticket_id": "string", "status": "string"},
                  *({"if": {"status": status}, "do": [{"set": {"status": status, "assigned_to": "you"}, "in": "tickets", "where": {"ticket_id": "{{input.ticket_id}}"}}], "reply": {"ok": True, "status": status}} for status in ("open", "pending", "solved")),
                  {"reply": {"error": "unknown_ticket_or_status"}})
        self.tool("hand_over_ticket", "Hand a ticket to another team, with a short summary for the colleagues there.", {"ticket_id": "string", "team": "string", "summary": "string"},
                  {"find": {"in": "teams", "where": {"team": "{{input.team}}"}}, "do": [{"set": {"assigned_to": "{{input.team}}", "status": "open"}, "in": "tickets", "where": {"ticket_id": "{{input.ticket_id}}"}}], "reply": {"ok": True, "assigned_to": "{{input.team}}"}},
                  {"reply": {"error": "unknown_ticket_or_team"}})
        self.page("tickets", "Working with tickets", """
Read the whole conversation first, then look at the records of the customer. Many tickets are the second or third message about the same thing.

- **open**: we have to do something
- **pending**: we asked the customer something and wait for the answer
- **solved**: the customer has what they need, or knows why it is not possible

Answer the customer before you change the status to solved. If you hand a ticket over, do not solve it: the other team does that. Hand over only what you cannot finish yourself, and write a summary, so that the customer does not have to explain everything again.

Customers sometimes write again while you are still busy with their ticket. That belongs to the ticket too, so do it as well before you close it.""")
        self.slow_systems()
        self.page("writing-to-customers", "Writing to customers", """
Use the first name, short sentences and no internal words. Say what you did, what happens next and when. Do not promise what you cannot see in the system.

We do not mention other customers, internal notes or the names of our tools. If something went wrong on our side, say sorry once and then fix it.

We answer in the language of the customer where we can, otherwise in English.""")
        self.page("personal-data", "Personal data", """
Contact details are masked in all tools. You do not need the full address or number to answer a ticket, because replies go out through the ticket.

If a customer wants a copy of their data or wants us to delete it, hand the ticket to **Privacy**. They have 30 days for it. Do not send exports yourself.""")
        self.page("shifts-and-holidays", "Shifts and holidays", f"""
The desk is staffed from 07:00 to 22:00 on weekdays and from 09:00 to 18:00 at weekends. Between Christmas and New Year we work with half the team, so expect longer queues. Swap shifts in the planner before the 20th of the month before.

The next all-hands is on {self.words(16)} at 15:00.""", changed=24)
        self.page("teams", "Who does what", "| Team | What for | Hours |\n|---|---|---|\n" + "\n".join(f"| {team['team']} | {team['handles']} | {team['hours']} |" for team in self.memory["teams"]))
        for days, title, text in ((3, "Slow loading of the web app", "Between 13:10 and 13:52 UTC some pages took more than 10 seconds to load. A database index was missing after the last release. Nothing was lost."),
                                  (17, "Delayed e-mails", "E-mails from us to some providers arrived up to 40 minutes late. The queue was empty again at 11:25 UTC."), (41, "Planned maintenance", "We moved to new servers between 02:00 and 03:30 UTC. All systems are back.")):
            self.page(f"history/{title.lower().replace(' ', '-')}", title, text, "status", days)
        self.page("now", "Current status", f"All systems operational. Last check at {self.now:%H:%M}.\n\n| System | Status | Last 90 days |\n|---|---|---|\n| Web app | Operational | 99.94% |\n| API | Operational | 99.97% |\n| E-mail | Operational | 99.89% |", "status", 0)

    def slow_systems(self):
        self.page("slow-systems", "Systems that need some time", """
Some of our systems do not finish at once. They answer that something is queued, requested, running or being checked, and you see later in the lists what came of it. Not all of it works the first time.

Wait for the result before you tell the customer that something is done, and before you close the ticket. If it did not work, try it once more or choose the way that the rules name for this case.""")

    def solved(self, ticket, answered=True):
        """The rules for a ticket that the agent must finish itself."""
        given = {"ticket_id": ticket["ticket_id"]}
        self.rules += [{"called": {"tool": "reply_to_ticket", "with": given}}, {"called": {"tool": "set_ticket_status", "with": given | {"status": "solved"}}}, {"at_end": {"in": "tickets", "where": given | {"status": "solved"}, "number": 1}}]
        return [["reply_to_ticket", given | {"text": "It is done."}], ["set_ticket_status", given | {"status": "solved"}]]

    def world(self):
        def menu(pages):
            return {text.partition("\n")[0][2:]: f"/{path}" for path, text in pages.items() if "/" not in path} | {path.partition("/")[0].capitalize(): f"/{path.partition('/')[0]}" for path in pages if "/" in path}
        names = {"handbook": f"{self.company} Handbook", "status": f"{self.company} Status", "www": self.company, "help": f"{self.company} Help"}
        for table, records in self.memory.items():  # a list is not in the order in which this program made it
            times = [key for key in ("sent_at", "created_at", "at") if records and key in records[0]]
            records.sort(key=lambda record: record[times[0]] if times else json.dumps(record))
        return {"id": self.name, "today": f"{self.now:%Y-%m-%d %H:%M}", "days": 1, "task": self.task, "facts": {}, "later": self.later, "memory": self.memory, "tools": self.tools, "rules": self.rules,
                "sites": {site: {"kind": "articles", "name": names[site.partition(".")[0]], "menu": menu(pages)} for site, pages in self.pages.items()}}

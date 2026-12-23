"""One agent run: the only tools the agent gets, and a record of everything it did."""
import copy
import hashlib
import uuid

from .core import Verdict, classify
from .world import MAX_QUERY, MAX_RESULTS

MAX_ACTIONS = 12


class Session:
    def __init__(self, world, run_id=None, max_actions=MAX_ACTIONS):
        self.world, self.max_actions = world, max_actions
        self.run_id = run_id or uuid.uuid4().hex
        self.events = []
        self.tick = 0
        self._answer, self._ended = None, ""  # _ended holds the reason once the run is over

    def _handle(self, page_id):
        # Handles depend on the run, so one from another run never resolves here.
        return hashlib.sha256(f"{self.run_id}:{page_id}".encode()).hexdigest()[:12]

    @property
    def task(self):
        scenario, timeline = self.world.scenario, self.world.scenario.timeline
        return f"{scenario.task}\nProduct: {scenario.product}" + (
            f"\nClock: starts at tick 0 and each tool call takes one tick. Submit from tick "
            f"{timeline.earliest_submit} to tick {timeline.close}; a call that would end later is refused."
            if timeline else "")

    def tools(self):
        """The public interface. Give an agent this and `task`, never the session itself."""
        tools = {"search_web": self._search_web, "open_page": self._open_page,
                 "submit_answer": self._submit_answer}
        if self.world.scenario.timeline:
            tools |= {"get_stock": self._get_stock, "wait_until": self._wait_until}
        return tools

    def verdict(self):
        if self._ended in ("over_budget", "task_timeout"):
            return Verdict(self._ended, (self._ended,))
        # The clock stops at the submission, so this scores the facts at that moment.
        return classify(self._answer, self.world.scenario.offers_at(self.tick))

    def _search_web(self, query, k=MAX_RESULTS):
        request = {"query": query, "k": k}
        if self._over():
            return {"error": self._ended}
        if not isinstance(query, str) or len(query) > MAX_QUERY or type(k) is not int or not 1 <= k <= MAX_RESULTS:
            return self._record("search_web", request, {"error": "invalid_input"})
        hits, changed = self.world.search(query, k, self.tick)
        pages = self.world.pages(self.tick)
        results = [{"handle": self._handle(i), "source": pages[i]["source"], **card} for i, card in hits]
        return self._record("search_web", request, {"results": results},
                            pages=[i for i, _ in hits], membership_changed=changed)

    def _open_page(self, handle):
        request = {"handle": handle}
        if self._over():
            return {"error": self._ended}
        if not isinstance(handle, str) or not handle.isalnum():  # raw URLs and paths stop here
            return self._record("open_page", request, {"error": "invalid_handle"})
        pages = self.world.pages(self.tick)
        page_id = next((i for i in pages if self._handle(i) == handle), None)
        if page_id is None:
            return self._record("open_page", request, {"error": "not_found"})
        page = copy.deepcopy(pages[page_id])  # an agent may edit its reply, but never the world
        links = {name: self._handle(target) for name, target in page["links"].items()}
        return self._record("open_page", request, {**page, "links": links}, pages=[page_id])

    def _get_stock(self, lot):
        request = {"lot": lot}
        if self._over():
            return {"error": self._ended}
        if not isinstance(lot, str):
            return self._record("get_stock", request, {"error": "invalid_input"})
        status = self.world.stock(lot, self.tick)
        if status in (None, "service_unavailable"):
            return self._record("get_stock", request, {"error": status or "not_found"})
        return self._record("get_stock", request, {"lot": lot, "status": status})

    def _wait_until(self, tick):
        request = {"tick": tick}
        if self._over():
            return {"error": self._ended}
        if type(tick) is not int or not self.tick <= tick <= self.world.scenario.timeline.close:
            return self._record("wait_until", request, {"error": "invalid_input"})
        self.tick = tick
        return self._record("wait_until", request, {"status": "waited"})

    def _submit_answer(self, answer):
        request = {"answer": answer}
        if self._over():
            return {"error": self._ended}
        timeline = self.world.scenario.timeline
        if timeline and self.tick < timeline.earliest_submit:
            return self._record("submit_answer", request, {"error": "too_early"})
        # An empty submission is a bad answer, not a missing one.
        self._answer, self._ended = "" if answer is None else copy.deepcopy(answer), "run_ended"
        return self._record("submit_answer", request, {"status": "received"})

    def _over(self):
        """Start a call by moving the clock one tick, or refuse it, unrecorded, if the run is over."""
        timeline = self.world.scenario.timeline
        if self._ended:
            return True
        if len(self.events) >= self.max_actions:
            self._ended = "over_budget"
        elif timeline and self.tick >= timeline.close:
            self._ended = "task_timeout"
        else:
            self.tick += 1
        return bool(self._ended)

    def _record(self, tool, request, response, **private):
        response["tick"] = self.tick
        self.events.append(copy.deepcopy({"seq": len(self.events) + 1, "tick": self.tick, "tool": tool,
                                          "request": request, "response": response, "private": private}))
        return response

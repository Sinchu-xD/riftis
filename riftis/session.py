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
        self._answer, self._ended = None, ""  # _ended holds the reason once the run is over
        # Handles depend on the run, so one from another run never resolves here.
        self._pages = {self._handle(page_id): page_id for page_id in world.pages}

    def _handle(self, page_id):
        return hashlib.sha256(f"{self.run_id}:{page_id}".encode()).hexdigest()[:12]

    @property
    def task(self):
        return self.world.scenario.task

    def tools(self):
        """The public interface. Give an agent this and `task`, never the session itself."""
        return {"search_web": self._search_web, "open_page": self._open_page,
                "submit_answer": self._submit_answer}

    def verdict(self):
        if self._ended == "over_budget":
            return Verdict("over_budget", ("over_budget",))
        return classify(self._answer, self.world.scenario.offers)

    def _search_web(self, query, k=MAX_RESULTS):
        request = {"query": query, "k": k}
        if self._over():
            return {"error": self._ended}
        if not isinstance(query, str) or len(query) > MAX_QUERY or type(k) is not int or not 1 <= k <= MAX_RESULTS:
            return self._record("search_web", request, {"error": "invalid_input"})
        ids, changed = self.world.search(query, k)
        results = [{"handle": self._handle(i), "source": self.world.pages[i]["source"],
                    **self.world.cards[i]} for i in ids]
        return self._record("search_web", request, {"results": results},
                            pages=ids, membership_changed=changed)

    def _open_page(self, handle):
        request = {"handle": handle}
        if self._over():
            return {"error": self._ended}
        if not isinstance(handle, str) or not handle.isalnum():  # raw URLs and paths stop here
            return self._record("open_page", request, {"error": "invalid_handle"})
        page_id = self._pages.get(handle)
        if page_id is None:
            return self._record("open_page", request, {"error": "not_found"})
        page = self.world.pages[page_id]
        links = {name: self._handle(target) for name, target in page["links"].items()}
        return self._record("open_page", request, {**page, "links": links}, pages=[page_id])

    def _submit_answer(self, answer):
        request = {"answer": answer}
        if self._over():
            return {"error": self._ended}
        # An empty submission is a bad answer, not a missing one.
        self._answer, self._ended = "" if answer is None else copy.deepcopy(answer), "run_ended"
        return self._record("submit_answer", request, {"status": "received"})

    def _over(self):
        """Stop a runaway agent. Calls after the end are refused and not recorded."""
        if not self._ended and len(self.events) >= self.max_actions:
            self._ended = "over_budget"
        return bool(self._ended)

    def _record(self, tool, request, response, **private):
        self.events.append(copy.deepcopy({"seq": len(self.events) + 1, "tool": tool,
                                          "request": request, "response": response, "private": private}))
        return response

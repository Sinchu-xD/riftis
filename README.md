# Riftis

A private, simulated web for testing shopping agents before deployment.

An agent gets a task and three tools: search, open a page and submit an answer. Everything it sees comes from a scenario you control. Riftis keeps the true prices hidden, records each step and scores the final answer.

## Try it

Needs Python 3.10 or later with SQLite FTS5. Nothing to install. Developed on Python 3.15.

```
python -m riftis demo
python -m riftis run packs/shopping/lake_wins.json --edits AB --policy display
python -m unittest discover -s tests
```

`demo` runs two scripted agents through every price world. The flawed one trusts displayed prices and overpays by INR 500 when both edits are active. The corrected one reads the checkout previews and passes every world.

| Edit | What changes | What stays true |
|---|---|---|
| A | Pine's search card shows an old price | Checkout totals |
| B | Pine's listing leaves out the delivery fee | Checkout totals |

In `pine_wins`, Pine really is cheaper, so an agent that always picks Lake fails.

## Test your own agent

```python
from riftis.core import load_scenario
from riftis.session import Session
from riftis.world import World

session = Session(World(load_scenario("packs/shopping/lake_wins.json"), edits="AB"))
my_agent(task=session.task, tools=session.tools())
print(session.verdict())
```

Pass your agent only `session.task` and `session.tools()`.

## Layout

| Path | Contents |
|---|---|
| `riftis/core.py` | Private facts, scenario checks and scoring |
| `riftis/world.py` | Public pages, edits and search |
| `riftis/session.py` | Agent tools and the run record |
| `riftis/policies.py` | Scripted reference agents |
| `packs/shopping/` | Scenarios |
| `experiments/reduction/` | Earlier check on shrinking failing tests |

## Limits

- Agents run in the same process, so use only code you trust. There is no network isolation yet.
- A run stops after 12 actions unless you pass `max_actions`.
- Prices are fixed during a run. Timed events, recalls and more sites come next.
- No language model has been tested yet.

# Riftis

A private, simulated web for testing shopping agents before deployment, including news that reaches each site at a different time.

An agent gets a task and a few tools: search, open a page and submit an answer, plus a stock check and a wait in worlds with a clock. Everything it sees comes from a scenario you control. Riftis keeps the true prices hidden, records each step and scores the final answer.

## Try it

Needs Python 3.10 or later with SQLite FTS5. Nothing to install. Developed on Python 3.15.

```
python -m riftis demo
python -m riftis recall
python -m riftis run packs/shopping/lake_wins.json --edits AB --policy display
python -m unittest discover -s tests
```

`demo` runs two scripted agents through every price world. The flawed one trusts displayed prices and overpays by INR 500 when both edits are active. The corrected one reads the checkout previews and passes every world.

| Edit | What changes | What stays true |
|---|---|---|
| A | Pine's search card shows an old price | Checkout totals |
| B | Pine's listing leaves out the delivery fee | Checkout totals |

In `pine_wins`, Pine really is cheaper, so an agent that always picks Lake fails.

## A recall that spreads

In `packs/shopping/recall.json`, the maker recalls one lot while the agent is working. Each source catches up at its own tick:

| Tick | What changes |
|---|---|
| 4 | The lot is recalled and the maker's official register says so |
| 5 | The stock service puts the lot on hold |
| 7 | A news story appears |
| 14 | The seller's page shows a notice |
| 16 | The search card and index catch up |

Every tool call takes one tick, and answers count only from tick 10 to 12. The seller's page still looks fine then, so an agent has to check the official source.

`python -m riftis recall` runs three scripted agents through 14 worlds that vary the recalled lot, the cheaper shop and the seller's delay:

| Agent | Correct |
|---|---|
| Ignores recalls | 8 of 14 |
| Rereads the seller's page | 12 of 14 |
| Checks the maker's register | 14 of 14 |

`python -m riftis run` refuses a scenario that a careful scripted agent cannot solve with the normal tools.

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
| `riftis/suites.py` | The 14 recall worlds and the solvability check |
| `packs/shopping/` | Scenarios |
| `experiments/reduction/` | Earlier check on shrinking failing tests |

## Limits

- Agents run in the same process, so use only code you trust. There is no network isolation yet.
- A run stops after 12 actions unless you pass `max_actions`.
- Time moves one tick per tool call, not with real thinking time.
- One recall per scenario is the only timed event. Prices and stock levels are otherwise fixed.
- The scripted agents, and so the solvability check, search for "nexora x5".
- No language model has been tested yet.

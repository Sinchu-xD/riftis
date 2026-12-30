# Riftis

**A private, simulated web for evaluating AI agents before deployment.**

AI agents increasingly act on the open web: they read, compare, book and buy. Testing them there is slow, costly and hard to repeat, and mistakes have real consequences. Riftis gives an agent a web of its own, in which every page, product and event is under the control of the developer and the correct outcome is known.

```mermaid
flowchart LR
    A[Description of a world] --> B[Simulated web]
    B <--> C[Agent in a sandbox]
    B --> D[Verdict, evidence and failure analysis]
```

## Overview

A page that is hard to read is only one way in which a web agent can fail. Information can also be outdated, incomplete or contradictory, and the situation can change while the agent is working. Riftis is built to create such situations deliberately and to measure how an agent handles them.

- **Worlds on request.** A developer describes a world in plain language, and a language model builds it. Worlds can also be written by hand.
- **A familiar web.** Agents open sites by their real addresses with ordinary web requests, and can use tools that belong to the world. All content is invented.
- **Time that passes.** News reaches each site at its own moment, sources disagree for a while, and deadlines pass while the agent acts.
- **Verdicts from facts.** A run is scored against the true state of the world, not by the opinion of another model.
- **Repeated trials.** Riftis reports how reliable an agent is, compares two versions of it, and groups their failures.
- **Words beside facts.** If an agent reports success although the task failed, the report shows its words next to what really happened.
- **Isolation.** Agents run in a sandbox without access to the internet, your files or your credentials.

Riftis provides the environment, not the agent. It runs agents written in Python and can connect them to a language model through the common interfaces of OpenAI and Anthropic.

## Getting started

Riftis needs Python 3.15 and, to run your own agents, [Docker](https://www.docker.com/products/docker-desktop/). It has no other dependencies.

```
python -m riftis demo
python -m riftis run packs/web/no_humans --agent examples/web_agent.py
python -m riftis test packs/web/no_humans --agent examples/web_agent.py --runs 10
```

The first command shows two scripted agents in a small shopping world. The second lets an example agent use a world of three websites, and the third repeats its task and reports how reliable it is. `python -m riftis --help` lists all commands.

## Selected findings

Early experiments with Qwen3.5-4B, a small language model on a local computer, show why controlled worlds are useful:

- **Change is harder than choice.** The model chose correctly in 27 of 28 shopping worlds. When the cheaper product was recalled during the task, it chose correctly in only 8 of the same 28.
- **A correct answer can be a guess.** In 25 of those 27 successes, the model had not seen the information that it needed to be sure.
- **One run is not enough.** In a simple shop, the model passed about nine out of ten repeated runs of the same task. A single run would usually have shown no problem.

These numbers describe one small model in a few simulated worlds. They are not a benchmark.

## Limitations

Riftis is a research prototype.

- Results have not yet been compared with the behaviour of agents on real websites.
- Only one small, local language model has been evaluated systematically. Cloud services and agents that control a graphical browser have not been tested.
- The simulated sites are simpler than real ones. They have no scripts, pictures or user accounts, and a determined agent can discover that the web is simulated. Notices and menus that stand on every page must be written by hand, because `build` does not make them.
- A world built by a language model can contain mistakes. Automatic checks find some of them, so review a world before relying on it.
- The sandbox has not been reviewed by outside experts and is not meant for malicious software. The container has been tested only with Docker Desktop on Windows.

## Citation

```bibtex
@software{riftis,
  author = {Kabra, Priyansh},
  title  = {Riftis: A Private, Simulated Web for Evaluating AI Agents},
  year   = {2026},
  url    = {https://github.com/priyansh1210/riftis}
}
```

## Licence

No licence has been granted yet, and all rights are reserved. Please open an issue to ask about use, collaboration or research.

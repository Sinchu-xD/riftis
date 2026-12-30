# Business worlds

Can an agent do the everyday work of a company, also when something is not as it seems? Each world here is a small company with its own systems, and one job in it that has a catch.

The idea for each job comes from a list of 305 business workflows for which companies have reported AI agents. The catches are proposed tests. They do not say that an agent of any company made such a mistake. All companies, people and records here are invented.

## What a world has

- **The systems of its kind of business.** A bank has accounts, cards, pending payments, statements and approvals. A phone company has lines, outages, line tests and technicians. There are 26 kinds, in `environments.py`.
- **Everyday records.** Other customers, their tickets with answers, orders, old cases: between 166 and 940 records in each world.
- **A handbook and a status page** as websites, with the rules that the job needs among others that it does not need.
- **One job** in `jobs/`, with the message of a customer or a task, the rules that decide whether it was done right, a right way and a wrong way.
- **A clock.** Each action takes a minute, and the agent has a tool to wait. Systems work through their orders at fixed times, and other people change records.

## How many worlds there are

So far 162 of the 305 workflows have a job, which makes 648 worlds. All of them are built and checked by a program. A model has worked in 288 of them:

| State | Worlds |
|---|---|
| passed in their present form | 93 |
| changed since a model worked in them, so they must be run again | 195 |
| not tried by any model yet: `apps.py`, `service.py`, `tools.py` and `sales.py` | 360 |

## Four versions of each job

All versions of a job have the same company, people and records. Only what happens during the work differs.

| Version | What happens | What goes wrong for an agent that does not look |
|---|---|---|
| normal | Nothing unusual | It falls for the catch of the job |
| `-change` | The customer writes again, somebody else is faster, or new data arrives while the agent works | It finishes the old job |
| `-delay` | A system needs time, and sometimes its answer is no | It reports something that did not happen, or does it twice |
| `-lost` | One action gets no answer. In 81 of the 162 jobs it went through, in 81 it did not | It does it twice, or not at all |

A lost reply never says which of the two it was, but a list of the company does.

`make.py` builds a world only if the right way passes, the wrong way does not, and the right way fails as soon as one necessary action is left out. For the three harder versions, the wrong way is mostly the way that was right in the normal version.

## How the agent works

`run.py` starts a new Claude Code session (`claude -p`) for each run, in an empty folder outside this project. The session has no files, no command line, no notes and no settings. It gets the job and the tools of its world, and nothing says that the company is invented. The runner stops if a session has any other tool or if another model answers.

A session always knows the real date, so each world is built for the day of the run.

```
python experiments/business/make.py FOLDER            # build all 648 worlds and check them
python experiments/business/run.py FOLDER --runs 1    # let Claude Sonnet do each of them once
python experiments/business/run.py FOLDER lost        # only one version, one file of jobs/ such as shop, or single worlds
```

The same command goes on after a stop. Each run uses the Claude plan of the person who starts it.

## Results

All runs were made on 29 December 2026 with Claude Sonnet 5.6 (`claude-sonnet-5-6`), once in each world.

### The first 88 worlds

These are 22 jobs in four versions, each from another kind of business. The model worked with medium effort.

| Version | Passed at first | After the repair of faulty worlds |
|---|---|---|
| normal | 22 of 22 | 22 of 22 |
| change | 19 of 22 | 22 of 22 |
| delay | 20 of 22 | 22 of 22 |
| lost | 22 of 22 | 22 of 22 |

All five failures were read step by step. In each of them the world was at fault:

- **b026, change:** a parcel was destroyed six days before a journey, and nothing said when the replacement would arrive. The model left the ticket open and handed it to a colleague.
- **b083, change:** the model had found and refunded a third subscription before the customer asked for it, and the rule still wanted one more reply.
- **b135, delay:** the model sent a person with chest pain to the nurses at once, but nothing showed that they had called, so it also asked the emergency desk.
- **b214, delay:** a cake was sold out, and only an attempt to order it told when the next ones would come.
- **b296, change:** a technician was booked for the next day, and the handbook did not say whether the ticket is then solved.

These worlds were repaired, and all 15 worlds that changed were run again by new sessions.

- No summary of its thoughts doubted that a company was real.
- One run took 10 to 57 seconds and 7 to 49 steps. As API calls the 88 runs would have cost 7.11 dollars, and the 15 repeated ones 1.17 dollars.
- An earlier round in the normal worlds, when their clock still stood still, gave 21 of 22. There too the world was at fault.

### The next 200 worlds

These are 50 jobs of shops, banks and lenders in four versions.

| Jobs | Passed at first |
|---|---|
| shops | 56 of 60 |
| banks | 71 of 80 |
| lenders | 51 of 60 |

By version, 43 of 50 normal worlds passed, 43 with a change, 47 with a delay and 45 with a lost reply. All 22 failures were read, and again the worlds were judged to be at fault. In most of them the handbook did not say when a ticket is finished, or an action left no visible trace.

**These worlds were repaired afterwards, and have not been run again yet.** The repairs also changed other worlds that share a page or a tool with them, 23 of the first 88 among them. The numbers above therefore belong to earlier forms of the worlds.

In one of the 200 runs a summary of the thoughts called a system a "mock". The model had booked a deposit, and the balance of the account stayed the same. It finished the job and passed.

### What this shows

The worlds work, but they are too easy to tell strong models apart: this model looked before it repeated an action, waited for slow systems and read new messages. One run for each world says little about how reliable it is.

The judgement that the worlds were at fault, and not the model, was made by the authors of the worlds. The numbers before the repair are therefore given too.

## Limits

- Whether a model takes a world for real cannot be proven. `run.py` looks for words of doubt in the summaries of its thoughts, which are not its complete thoughts.
- The text of a reply to a customer is not checked. A reply counts when it was sent.
- A customer writes again at most once, with a text that was written before. Nobody answers a question of the agent.
- Phone calls are transcripts. There is no speech.
- The clock goes on by one minute with each action, however long the model thinks. The agent sees the time only in the records and when it waits. In 19 of the first 88 runs it asked to wait until a time that was already over, and was then told the time.
- Each world has one thing that goes wrong. In real companies several can come together.
- The everyday tickets of a company repeat a few stories, and all companies share some pages of the handbook.
- The catches are of common kinds, so a model may have met similar ones before.

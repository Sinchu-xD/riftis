# Does a test in Riftis predict what an agent does on the real web?

**This is not answered yet.** Here are the tools, the tasks, a small pilot and a trial of the tasks on the invented side. The main runs have not been done.

## Method

The same agent gets the same questions with the same tools and limits on three sides:

| Side | What the agent reads |
|---|---|
| real | www.gov.uk, live |
| copy | the same pages, stored when they are first opened |
| invented | a Riftis world with the same addresses, but with other amounts and rules, in our own words |

If the pass rates of the tasks on the invented side go up and down with those on the real side, a test in Riftis says something about the real web. The real side is also compared with itself, because no test can predict more than that.

`tasks.json` has 200 questions. Most of them need a calculation or a rule with an exception, and 19 need two pages. For each side it holds the right answer, how it is worked out, and the texts on the pages from which it follows. The runner checks these texts on the real site before and after the runs. The two sides never have the same answer.

`world/` is the invented side. Like the real pages, each of its pages carries a notice, menus and a long list of links.

## The way out

The agent stays in the container without a network. `live.py` fetches the pages for it: only from GOV.UK, one request a second, only what the site's robots.txt allows, without forms, cookies or searches, and it stops when the site asks for less. GOV.UK [allows this](https://www.gov.uk/help/reuse-govuk-content) within its rules. On all three sides, the agent is refused the same addresses.

```
python experiments/real_web/pilot.py FOLDER --model NAME --model-url http://127.0.0.1:8080/v1 --runs 3
```

If a study stops, the same command goes on where it was, with the same copy of the pages. It refuses to go on when a setting or a file has changed. When the model service stops answering, the study stops too, and the runs that this broke are done again. `--sides invented` runs only the invented side and asks the real site for nothing but its `robots.txt`.

## Pilot

27 December 2026, Qwen3.5-4B (Q4_K_M), 3 easy tasks, 5 runs on each side. These tasks are not among the 200, and the invented pages were shorter then.

| Side | Passed |
|---|---|
| real | 14 of 15 |
| copy | 15 of 15 |
| invented | 13 of 15 |

Without any page, the model knew 0 of 15 answers. The tasks were too easy to say anything about prediction. The only failure on the real site was a full memory of the model: the real pages were much longer.

## Trial of the 200 questions

29 December 2026, the same model, each question once, only on the invented side. This shows how hard the questions are, and nothing about the real web.

| Result | Questions |
|---|---|
| right | 115 of 200 |
| wrong | 68 |
| stopped at the limit of tokens or steps | 17 |

In 57 of the 85 failures the model never opened all the pages that it needed. In the other 28 it had them and still answered wrong. Reading these 28 again showed no question with a mistake. Of the wrong answers, 4 were the right ones for the real site, so the model may have known them by heart. The trial was stopped once, because the computer was short of memory, and continued.

## Limits

- The questions and the invented pages were written by someone who had read the real pages. A developer who writes a world from a description alone may get another result.
- The invented pages are still shorter: the agent sees about 6,100 characters on a page in the middle, and about 10,600 on the real one. The lists of links are shorter too, because each link must lead to a page.
- All tasks are questions about one government site. Shops, forms and logins are not covered.
- Each answer was checked by a program against the pages. That the questions have only one meaning was checked only by reading them again.
- The runner makes at most 6,000 requests to the real site in one study.

The questions refer to texts from GOV.UK, which are under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).

## Trial of 20 tasks on the real website

On 29 December 2026 Qwen3.5-4B did 20 of the 200 tasks once on the real GOV.UK, with room for 65,536 tokens: 18 passed, one gave a wrong answer and one reached the limit of 25 steps. In the trial above, the invented counterparts of the same 20 tasks passed 12 times. One run each is too little to compare the two. The longest conversation had 44,765 tokens, so the room is enough. One task was solved with a single page at an address that the model did not have to look for, which is why the main runs also ask every question without any page.

The main runs leave out the stored copy. In the pilot it gave nearly the same result as the real website (15 and 14 of 15).

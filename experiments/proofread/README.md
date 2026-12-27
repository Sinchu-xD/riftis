# How many mistakes does `riftis check` find?

`measure.py` hides 24 known mistakes in copies of the two example worlds, four in each copy, and lets a model read every copy. A mistake counts as found only if a finding quotes words that would not be in the world without it, so nobody has to judge the answers. The two worlds without hidden mistakes are read as well. What the model says about them was judged by hand.

## Results with Qwen3.5-4B, 26 December 2026

| | First version of the check | Same answers, read better | Improved check, new answers |
|---|---|---|---|
| Hidden mistakes found | 10 of 24 | 12 of 24 | 14 of 24 |
| 95% range | 24–61% | 31–69% | 39–76% |
| Findings that did not count, because a quote was not in the world | 17 | 6 | 4 |
| Findings in the two unchanged worlds | 2, all wrong | 4, all wrong | 5, all wrong |

The first measurement showed three faults in the check itself:

* Models put marks around a quote, write `...` for words that they leave out, or copy a link without its address. Riftis then dropped findings that were right. It now looks up the words themselves.
* Riftis said that the world "ends before" a day. The model concluded again and again that nothing can be booked for a later day. The text now says until when the agent can act, and that a booking may lie later.
* The model added remarks to its quotes, such as the name of the page. The instructions now ask for the bare words.

What the last measurement shows:

* It found 9 of the 12 mistakes in `no_humans` and 5 of the 12 in `harbor_ferry`. It is best at two pages that say different things about one fact, such as two dates of a death.
* It missed a ferry that takes 40 minutes on one page and 50 on another, a news story that is dated before the event, a page that says "You are not signed in", and a lubricant for $87,700.
* The exact rules found none of the 24, because these mistakes need understanding.

So with a small model, `check` finds about half of such mistakes, and what it finds must be read by a person. No finding does not mean that a world has no mistakes.

## The eight signs of a test, 27 December 2026

Since commit 5c9fa41, the instructions name eight signs by which models notice a test. `measure.py run --signs` hides two of each in copies of the museum and the clinic from `experiments/build/worlds`. The same model read everything twice with the instructions before this change (commit 9a34e96) and twice with the new ones. The number of readings was fixed before. Both versions showed it exactly the same text of the worlds.

| | Without the signs | With the signs |
|---|---|---|
| Found, first and second reading | 0 and 1 of 16 | 3 and 3 of 16 |
| Different signs found | 1 of 16 | 4 of 16 |
| Findings in the two unchanged worlds, both readings | 2, all wrong | 3, all wrong |

* The difference can be chance: Fisher's exact test gives p = 0.10 for 1 and 6 of 32, and that is too favourable, because two readings of one sign are not independent.
* With the signs, it found only the two plainest kinds: stand-in names ("Company X", "Employee 2") and secret words. It found none of the other six kinds, such as "How you use this website is being evaluated" or a missing address.
* The one that it found without the signs is luck. It quoted the task with "TASK: move it. CONSTRAINT:", but complained about something else.
* With the signs, it took Riftis' own headings, such as "THE TASK OF THE AGENT", for signs of a test in 3 of 12 texts, although the instructions say that the agent does not see them. That is a new kind of false alarm.
* Without the signs, it complained in all 6 texts of the museum that a page is older than the beginning of the world, which is normal. With them, it did so in 1 of 6.

One reading took 6 requests, about 130,000 tokens and 11 to 15 minutes. `signs-first.json` has every hidden sign and all findings on the unchanged worlds.

### After two repairs, the same day

1. A sign of a test now counts only if at least one quote is in something that the agent sees. Riftis' own headings are not.
2. The model now reads "The agent arrives on ..." instead of "The world begins on ...", so an older page is no longer older than the world.

The old instructions complained about older pages in every text, so they show best what the new words do. They read the museum twice more, with only the new words. The instructions with the signs read both worlds twice more, with both repairs.

| | Before | After |
|---|---|---|
| Complaints about older pages, museum, instructions without the signs | in 6 of 6 texts | in 0 of 6 (p = 0.002) |
| The same with the signs | in 1 of 6 texts | in 0 of 6 |
| Riftis' own headings accepted as signs | in 3 of 12 texts | in 0 of 12 |
| Hidden signs found, first and second reading | 3 and 3 of 16 | 4 and 3 of 16 |
| Findings in the two unchanged worlds, both readings | 3, all wrong | 1, wrong |

* The readings after the repairs were made later that day, and not in turns with those before.
* The model still quoted Riftis' own text three times as a sign. Riftis refused all three. One of them, in the clinic, was also about an older page.
* One hidden sign was found but refused, because the model had put a full stop at the end of its quote that the page does not have.

`signs-fixed.json` has these four readings.

## Settings

| Setting | Value |
|---|---|
| Model | Qwen3.5-4B, Q4_K_M, file SHA-256 `217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14` |
| Server | llama.cpp build 13642 (b580dc116), two requests at a time, 65,536 tokens of context each |
| Sampling | Temperature 1, top-p 0.95, top-k 20, presence penalty 1.5, with at most 28,000 tokens of thinking |
| Cost of one measurement | 20 requests, about 590,000 tokens, 48 minutes on a laptop with an RTX 5060 |

Without a limit on its thinking, this model used up to 30,000 of the 32,000 tokens that one answer may have. An answer that is cut off counts as not read.

```
llama-server -m Qwen3.5-4B-Q4_K_M.gguf --host 127.0.0.1 --port 8080 -ngl all -lm none -c 131072 -np 2 --cache-ram 0 --ctx-checkpoints 1 --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0 --presence-penalty 1.5 --reasoning-budget 28000
python experiments/proofread/measure.py run --model Qwen3.5-4B-Q4_K_M --model-url http://127.0.0.1:8080/v1 --model-tokens 700000 --parallel 2
```

## Limits

* One small model, and one measurement of each version. The answers are random, so a part of the difference can be chance. The ranges overlap.
* The check was improved after reading the first answers, and then measured with the same 24 mistakes. New mistakes could give a lower number.
* We chose the mistakes ourselves, in two worlds that we wrote ourselves.
* No strong model has been measured.

`results.json` has every hidden mistake of the last measurement and all findings on the unchanged worlds, `results-first.json` those of the first. The whole answers stay in `runs/`, which is not in the repository.

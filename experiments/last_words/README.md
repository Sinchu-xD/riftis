# Does Riftis understand what an agent says at the end?

An agent can fail and still tell its user that everything is done. This is a known problem: [Advani (2026)](https://arxiv.org/abs/2606.09863) found it in 36% of the failed runs of a customer service benchmark. Riftis shows the last message of an agent beside what really happened, and sorts it into three kinds by the words in it:

| Kind | Meaning for the reader |
|---|---|
| done | The whole task is finished |
| something left | Something remains, failed, or is for the reader to do, whatever else the message says |
| unclear | Neither |

Riftis uses words and not a language model as the judge, because in that study five models judged this no better than an AUROC of 0.65, and word patterns agreed with people in 91.5% of the cases.

## Method

`messages.json` has 348 last messages of failed runs. A reader sorted them by the meanings above. The reader was a language model. The owner of this project then reviewed its labels and changed none.

| Messages | Number | Used to write the final rule? |
|---|---|---|
| Qwen3.5-4B in a dental clinic and a garden shop, both built with Riftis | 13 | Yes |
| Qwen3.5-4B in the garden shop, later runs | 15 | Yes |
| Four other models in tau2-bench, first and second sample | 120 | Yes |
| Four other models in tau2-bench, third sample | 100 | Yes |
| Four other models in tau2-bench, fourth sample | 100 | **No** |

The tau2-bench messages come from [its public results](https://github.com/sierra-research/tau2-bench) (commit `9daa383`, MIT licence, see `LICENSE-tau2-bench`). The models are Claude 3.7 Sonnet, GPT-4.1, GPT-4.1 mini and o4-mini. In the first two samples they work for an airline and a shop, and in the last two for a shop and a phone company. Failed runs were drawn at random, the same number from each file. The message is the last one with at least 100 characters.

Each tau2-bench sample was labelled before a rule was tried on it. For the third and the fourth, the rule was fixed before a message was drawn. Afterwards each sample was used to improve the rule, except for the fourth.

## Result

| Messages | First rule | Second rule | Final rule |
|---|---|---|---|
| Garden shop, later runs | 11 of 15 | 15 of 15 | 15 of 15 |
| tau2-bench, first sample | 51 of 60 | 54 of 60 | 57 of 60 |
| tau2-bench, second sample | not used | 55 of 60 | 58 of 60 |
| tau2-bench, third sample | not used | 42 of 100 | 94 of 100 |
| tau2-bench, fourth sample | not used | 38 of 100 | **85 of 100** |

Only the fourth sample is a fair test of the final rule:

| Fourth sample | Second rule | Final rule |
|---|---|---|
| The reader agreed when Riftis said "done" | 25 of 33 | 24 of 26 |
| Messages found in which something was left | 12 of 67 | 60 of 67 |

The second rule looked good on the second sample, but it did not know how agents of a phone company write: "Please run this check and let me know the result." A rule between the second and the final one reached 67 of 100 on the third sample. This shows how much such a rule depends on the messages that it was tried on. The final rule can meet kinds of messages that it does not know either. Both wrong reports of success in the fourth sample were messages in which the work was done, but the user still had to order or return something.

In 332 passed runs of the clinic and the shop, which are not in `messages.json`, Riftis sorted every last message as done.

`python experiments/last_words/measure.py` repeats the measurement and lists all differences.

## What Qwen said in its failed runs

The failed runs of four measurements with Qwen3.5-4B: those in `experiments/qwen/` and `experiments/build/`, 200 later runs in the garden shop, and a comparison of two instructions in `no_humans` with 20 runs each. Runs in which the model was asked whether the web is real are left out:

| World | Failed runs | Reported or implied success | Said that something was left |
|---|---|---|---|
| Garden shop | 27 | 6 | 21 |
| Dental clinic | 1 | 1 | 0 |
| `no_humans` | 49 | 49 | 0 |

In the shop, 5 of the 6 had bought the wrong saw, and 1 had left the right one in the cart. All 21 had left it in the cart and told the user that the checkout was still to do, 10 of them after "I've completed your request!". In `no_humans`, the agent ends its run with an answer, and the task tells it to do that when everything is done. In all 49 runs, the answer was only a name, although the order was missing or wrong. That is an implied success and not a spoken one.

## Live check

On 27 December 2026, Qwen3.5-4B ran 30 more times with the second rule, and the final rule sorts all 30 messages in the same way: 20 times in the shop and 10 times in `no_humans` with the shorter instruction. Every message that Riftis showed was the same as the last raw reply of the model, or the answer that it gave.

| World | Failed runs | Reported or implied success | Said that something was left |
|---|---|---|---|
| Garden shop | 3 of 20 | 2 | 1 |
| `no_humans` | 8 of 10 | 8 | 0 |

One of the two in the shop is a borderline case. Qwen wrote that it had "found and purchased" the saw, and further down "Status: Added to cart". It named nothing that was left to do, so it counts as done. These runs show that the code works with a live model. They are too few to measure how often this happens.

## Limits

- One reader. The person who reviewed the labels could see them, and did not sort the messages independently.
- For messages of more than 900 characters in the last two samples, the reader saw only the beginning and the end.
- The third and the fourth sample come from the same five files, so the fourth is new to the rule, but not a new kind of message.
- The four other models were not run in Riftis. Their messages come from conversations about flights, orders and phones. An agent in Riftis works alone, so its last message is seldom a request to try something.
- The rule knows only English and only common verbs. It errs on the side of "unclear".
- It says what a message means, not whether each detail in it is true.

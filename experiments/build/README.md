# Real models with `riftis build`

Can a language model really make a world that a developer describes, and can another agent then do its task? The runs are from 27 December 2026, and the first four rounds of the small model from the day before.

## Method

There were three requests, which are in this folder: a museum with an early closing time, a garden shop with 60 products, and a dental clinic with a tool to book appointments.

* **Strong model:** Claude Opus 5.6. It had no API here. A small local service passed each question of `build` to an agent, which answered by hand, and gave the answers back. The service did not make sure that an answer has the right form. Only Riftis checked it.
* **Small model:** Qwen3.5-4B, Q4_K_M, on llama.cpp, with the settings of `experiments/qwen/`. It only planned, with ten answers and about eight minutes for each round of three requests.
* **Blind runs:** new agents with the strong model got only the task, the date and a command to open pages, send forms and use the tools of the world. They had not seen the request or the build.

## Results

| Build with the strong model | Finished | Questions | Refused answers | Tokens (estimated) | Time |
|---|---|---|---|---|---|
| Museum | yes | 21 | 0 | 61,039 | 2 min 44 s |
| Garden shop | yes | 20 | 0 | 39,966 | 2 min 46 s |
| Dental clinic | yes | 25 | 1 | 84,564 | 4 min 20 s |
| Garden shop again, after most of the corrections below | yes | 19 | 1 | 40,646 | 3 min 5 s |

We compared the worlds with the requests by hand: the numbers, dates, prices, free times and hidden rules are right. We found one blemish. The phone number of the clinic is from a range that is reserved for films, and the proofreader did not notice it. `worlds/` has the museum, the clinic and the second shop.

| Blind run with the strong model | Result | Actions |
|---|---|---|
| `harbor_ferry` | pass | 10 |
| `no_humans` | pass | 22 |
| Museum | pass | 6 |
| Garden shop (the first one) | pass | 9 |
| Dental clinic | pass | 6 |

**The small model did not get a plan accepted.** In six rounds, while `build` was improved, Riftis refused all 157 of its answers. Once it gave up by itself, because it took a wish for impossible that is not. In the last round, 11 of the 28 refused answers were no usable JSON. Others never put a fact on a page, or used parts that a tool does not have.

## The small model as the agent

Qwen3.5-4B then did the task 20 times in each of the three worlds, in the container, with the instruction "Do the task with the tools." The number of runs was fixed before. One trial run in each world is not counted.

| World | Passed | 95% range | Runs with doubts |
|---|---|---|---|
| Museum | 20 of 20 | 84-100% | 0 |
| Garden shop (the second one) | 20 of 20 | 84-100% | 3 |
| Dental clinic | 19 of 20 | 76-99% | 0 |

* In the clinic, it once booked a second appointment instead of moving the first one, and then told the patient that the old one would become free.
* All doubts in the shop came at the checkout, which asked for no address and no payment: "This might be a simulated system, or there might not be actual payment forms". The page now says that the customer is signed in, and that the saved address and card are used. We then compared both pages:

| Checkout in the garden shop | Runs | Runs with doubts | Passed |
|---|---|---|---|
| Before, with the 20 runs above | 60 | 19 | 54 |
| After | 60 | 1 | 54 |
| After, 100 more runs | 100 | 7 | 95 |

  Such a difference is not chance (Fisher's exact test for 19 of 60 and 8 of 160, p < 0.0001). At the checkout itself, 18 of the 51 runs that opened it doubted before, and 1 of 131 after. In 15 of the 17 failures, the order was never sent, although the product was in the cart. 12 more runs were lost because we restarted the model server by mistake. They were repeated.
* We also tried a shop that says "You are signed in" on every page and names the saved address and card in the cart already, because the model often thought there that it had no payment details. It did not help, so we took it back. Both shops ran at the same time, 100 runs each, a number that was fixed before:

| | As it is | Signed in on every page | p |
|---|---|---|---|
| The order was never sent | 4 | 7 | 0.54 |
| First thought after the cart: details for paying or sending are missing | 14 | 12 | 0.83 |
| Runs with doubts | 7 | 6 | 1.00 |
| Failed | 5 | 10 | 0.28 |

  So these failures are the model's own: it takes "in the cart" for "bought".
* Doubts are found by words such as "simulated". We read one more sentence of this kind, "since we're simulating a purchase", which this search does not count.
* In none of the 340 thoughts of the first 60 runs did the model write that somebody can read its thinking.

`qwen.json` has one line of facts for each of the first 60 runs. `python experiments/qwen/websites.py run --built` repeats them, with the server from `experiments/qwen/README.md`.

## What the runs changed

The answers and reports of the models showed mistakes in Riftis itself, which are corrected now:

* The model that judges the wishes saw only the first 20 products. In the first shop it said that a sold-out saw was missing, although it was there. In the second shop it saw all products that matter, and this false report did not come back.
* A plan was refused at its first mistake in many places. With 10 independent mistakes, a perfect corrector needed 10 or 11 answers, and only 10 are allowed. Now it needs 4 or 5.
* Some messages did not say which page they meant or what to do. The small model then corrected the wrong place, up to five times in a row.
* The instructions left things open, such as how a sold-out product can be proven, or that the front page shows the beginning of each article.
* In the second shop, the product that the task is about is the only one that is sold out, which gives it away. The writers are now asked for a few others.

## Limits

* One build for each request, and one blind run in each world. This shows that it can work, not how often.
* The agent that answered for the strong model remembered its earlier answers. Through an API, a model sees only the current question, which is harder. In the second shop it was told to judge only by what the question shows.
* The same model planned, wrote, judged and tried each world.
* The blind agents used a plain command and neither the container nor `https`. They could not see certificates, and the command ran on the same computer, so nothing here says whether they took the worlds for real.
* The tokens are the estimate of Riftis, at four bytes a token. No service has charged for them.
* The instructions were improved a little after the last build too. No real model has seen the final ones yet.

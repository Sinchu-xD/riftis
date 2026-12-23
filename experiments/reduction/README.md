# Riftis | A small test that can approve the wrong fix

Run `python check.py` in this folder with Python 3.10 or later and SQLite FTS5 enabled. On Windows, `py check.py` also works. No third-party packages, accounts or network are required. The script runs assertions and replaces results.json next to the script. The bundled JSON is one actual run. Runtime version strings and floating point scores may vary.

## What is tested

* A five-document synthetic collection, created for this example. The two product listings match “nexora x5”. Two checkout previews and a help page do not. Both listing links always exist. The baseline winner is Lake. The separate Pine-winning control has cheaper shipping.
* Edit A changes a cached price outside the index. B defers the fee on the indexed listing. C reverses the two ranks explicitly. D adds a review. E changes an ad label. F changes a colour word. Only the reference test includes C, so any order shift in the diagnostic comes from retrieval itself.
* The display policy estimates each price as the higher of the snippet and listing values. It fails only with both A and B across all 64 subsets. The separate shortcut policy immediately trusts a verified first result, otherwise using display. Only Pine has that badge. The checkout policy reads both preview totals. The review policy is a deliberately adverse control that prefers Pine when its review exists and reads checkout otherwise.
* Each response string lists four outcomes in order. 00 uses original text and order. 10 uses edited text only. 01 uses edited order only. 11 uses both. A 1 means overpayment, a 0 means pass in these valid two-offer cases. The first two characters in a mode refer to the switches, not edit IDs. A general implementation should store typed verdicts for all arms.
* The diagnostic starts with ABDEF and tests all 32 subsets and four policies. Keeping the last verdict alone retains B. Keeping all four outcomes retains AB. The display policy passes B but fails both AB and the full case. The review policy passes AB but fails the full case. The checkout policy passes every diagnostic world. All 120 deletion orders are checked using cached deterministic observations. These are permutations of one problem, not independent evidence of real-world performance.

Page 31 of the v3 blueprint summarises this result. No LLM, agent framework, checkpoint engine, browser, production corpus or original reviewer data was tested. Structured fields stand in for page parsing. Only the eligibility and ranking assumptions of this small example have been exercised. This is an illustrative experiment, not a released Riftis package.

## Matched size and a stronger constraint

All four pairs AB, BD, BE and BF produce overpayment on the shortcut policy in mode 11. Of these only AB catches the display error, while only BD catches the review error. Exhaustively requiring agreement on both the shortcut and review profiles yields a unique shortest subset ABD among these 32 worlds. This last result uses a known development policy, so the review policy no longer counts as an unseen fix. It demonstrates the cost of a stronger requirement, not an evaluation on independent patches.

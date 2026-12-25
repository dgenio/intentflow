# A check for rows that can never move on: interim results

**The scan is not finished: 157 of 218 programs so far.** The numbers below will change. `python3 report.py` prints them from `results.jsonl`.

The flow of a field says which changes a program allows, such as `shipping -> shipped`. A row is *stuck* if its flow still allows a change, but no two
undisturbed calls make one. The explorer looks for that since commit 9edd6e3, in every notation. We added the check after reading failures of
[the tournament](../tournament/RESULTS.md) and of [the maintenance experiment](../maintenance/RESULTS.md). Here it runs on the programs that agents left in both.

| Start of the exploration | Programs | Wrong by the hidden judge | Reported | Of these wrong | False alarms |
|---|---|---|---|---|---|
| what the agent's own tool would have used | 126 | 17 | 3 | 3 | 0 |
| the start of the hidden judge | 149 | 19 | 5 | 5 | 0 |

The five are `L1-python-tests-again`, `L1-python-tests-tickets`, `h1-ifl-edit-tickets`, `t-behaviours-again-1` and `t-cells-again-2`: three notations, one mistake. A crash leaves a mark that nothing removes.

- **This is hindsight.** The check was written after seeing some of these failures, so its catches do not show how many new mistakes it would find. The absence of false alarms says more.
- **It finds one kind of mistake.** 14 of 19 wrong programs are wrong in other ways.
- **Seven Python programs could not be checked**, because their agents declared `FLOWS` in a shape that our library ignored without a word. All seven were judged correct. The library now refuses such a declaration.
- One program of the `goals` language does not load in the scan, because its search and its checker disagree. Not explained yet.

# A check for rows that can never move on: results

The flow of a field says which changes a program allows, such as `shipping -> shipped`. A row is *stuck* if its flow still allows a change, but no two
undisturbed calls make one. The explorer looks for that since commit 9edd6e3, in every notation. We added the check after reading failures of
[the tournament](../tournament/RESULTS.md) and of [the maintenance experiment](../maintenance/RESULTS.md). Here it runs on all 178 programs that agents left in both and that have state to explore.

| Start of the exploration | Programs | Wrong by the hidden judge | Reported | Of these wrong | False alarms |
|---|---|---|---|---|---|
| what the agent's own tool would have used | 148 | 19 | 5 | 5 | 0 of 129 |
| the start of the hidden judge | 171 | 21 | 7 | 7 | 0 of 150 |

`python3 scan.py 2` repeats the scan, `python3 report.py` prints the table and every report from `results.jsonl`.

The seven are three Python programs, and one each in `ifl`, `behaviours`, `cells` and `goals`. Six have the same cause: a crash leaves a mark that nothing removes. In the seventh, `t-goals-returns-2`, the agent left a step out
and said so.

- **This is hindsight.** We wrote the check after seeing some of these failures, so its catches do not show how many new mistakes it would find. The absence of false alarms says more.
- **It finds one kind of mistake.** 14 of 21 wrong programs are wrong in other ways.
- **The idea is old.** States from which no progress is possible are what model checkers call deadlocks or violated liveness. New here is only that the declared flow says where to look, so nobody has to write a property.
- **A declaration that is ignored is worse than none.** Seven more programs, all Python and all for the task `tickets`, declared `FLOWS` in a shape that our library skipped without a word, so their flows were never
  enforced and cannot be checked here. All seven were judged correct. The library now refuses such a declaration. A language with a grammar for it cannot have this mistake, and one validation gives Python the same.
- One program did not load at first. The check had found its dead end, and the `goals` tool took that for a bug of its own. That is fixed, and the program was scanned again.

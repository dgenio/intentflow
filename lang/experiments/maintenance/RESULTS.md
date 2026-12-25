# Held-out maintenance experiment: results

Protocol: [PROTOCOL.md](PROTOCOL.md), committed in 5dd2e91 before the first run. All 98 planned runs are
reported. None was repeated. Raw data: every final program, verdict, cost and closing report is in `runs/`.
The tasks and the judge are now public and still have the checksums given in the protocol.

**The language did not help.** With the smaller model, programs in IFL were changed correctly less often than
programs in Python (21 of 28 against 41 of 42). With the larger model there was no difference between the two
arms that had the same tools (7 of 7 each). Tokens were about equal. The effect that points in favour of our
approach comes from written rules and the explorer, which work as a Python library, and it appeared only with the
larger model, on two tasks.

## Tables

`python3 analyse.py h1- h2- L1-` prints them from the raw data.
(It used to include the 20 runs of the pilot, whose names also begin with `h1-`. The tables here never did.)

### Smaller model tier, 70 runs

| Arm | Correct | New behaviour wrong | Old behaviour broken | Hidden rule broken | Output tokens | Context growth | Tool calls | Seconds |
|---|---|---|---|---|---|---|---|---|
| `python-tests` | 14/14 | 0 | 0 | 0 | 11,706 | 23,356 | 11.9 | 72 |
| `python-text` | 13/14 | 1 | 0 | 0 | 12,836 | 25,515 | 13.9 | 111 |
| `python-edit` | 14/14 | 0 | 0 | 0 | 15,708 | 30,791 | 14.4 | 150 |
| `ifl-text` | 10/14 | 3 | 1 | 2 | 12,630 | 26,052 | 11.9 | 104 |
| `ifl-edit` | 11/14 | 3 | 0 | 2 | 13,971 | 29,043 | 10.7 | 122 |

| Comparison | Pairs | Only the first correct | Only the second correct | p | Output tokens, first / second (95%) |
|---|---|---|---|---|---|
| rules and explorer: `python-text` / `python-tests` | 14 | 0 | 1 | 1.00 | 1.10 (0.79-1.36) |
| structured edits, Python: `python-edit` / `python-text` | 14 | 1 | 0 | 1.00 | 1.22 (1.06-1.49) |
| structured edits, IFL: `ifl-edit` / `ifl-text` | 14 | 1 | 0 | 1.00 | 1.11 (0.92-1.34) |
| language: `ifl-text` / `python-text` | 14 | 1 | 4 | 0.38 | 0.98 (0.91-1.12) |

### Larger model tier, 28 runs

| Arm | Correct | New behaviour wrong | Old behaviour broken | Hidden rule broken | Output tokens | Context growth | Tool calls | Seconds |
|---|---|---|---|---|---|---|---|---|
| `python-tests` | 5/7 | 1 | 1 | 0 | 4,369 | 14,180 | 4.9 | 33 |
| `python-text` | 7/7 | 0 | 0 | 0 | 4,817 | 15,267 | 5.6 | 69 |
| `ifl-text` | 7/7 | 0 | 0 | 0 | 4,577 | 15,552 | 5.3 | 65 |
| `ifl-edit` | 6/7 | 1 | 0 | 0 | 5,270 | 19,191 | 6.7 | 66 |

| Comparison | Pairs | Only the first correct | Only the second correct | p | Output tokens, first / second (95%) |
|---|---|---|---|---|---|
| rules and explorer: `python-text` / `python-tests` | 7 | 2 | 0 | 0.50 | 1.10 (0.93-1.45) |
| structured edits, IFL: `ifl-edit` / `ifl-text` | 7 | 0 | 1 | 1.00 | 1.15 (0.99-1.33) |
| language: `ifl-text` / `python-text` | 7 | 0 | 0 | 1.00 | 0.95 (0.84-1.08) |

None of these p-values is small. The numbers are too few to prove a difference in either direction. They are
enough to say that a large advantage of the language, which we had hoped for, is not there.

## Why runs failed

| Runs | Cause |
|---|---|
| all 4 smaller `tickets` runs in IFL | The program has to find out whether a payment took place. In IFL the name of an effect is the list of its calls that took place, which the guide said in half a sentence. The agents missed it and invented a second effect to ask with. The Python guide shows the same facility, `db.applied`, in a sentence of its own. **This is a difference in documentation as much as in language.** |
| `h2-ifl-text-again` | The same: the agent said that the program cannot ask, and declined the task. |
| `h2-ifl-edit-again`, `L1-ifl-edit-again` | An existing test contradicted the task. The edit tool cannot change tests, and the guide did not say that `tests.json` may be edited as a file. One agent left its work as a draft, the other left the behaviour out. Both said so. |
| `h1-ifl-text-returns` | Deleted a public function that other code uses. |
| `h1-python-text-again` | A lost third answer was not looked up. |
| `L1-python-tests-again`, `L1-python-tests-tickets` | After a crash, an order or booking stayed locked. In the second case the agent chose this and explained it. |

So 7 of the 8 failures in IFL come from what the guide and the edit tool made hard to find, not from the notation.
That is a hypothesis for the next version, not an excuse for this one: teaching a new language costs something, and
this is what the cost looks like.

## What we expected, and what happened

| Expected | Observed |
|---|---|
| Structured editing costs more tokens than text | Yes in all three comparisons (1.11 to 1.22 times), only once clearly |
| The language costs more tokens than Python | No, about equal (0.98 and 0.95) |
| A gain in correctness would come mostly from rules and explorer | No gain with the smaller model; with the larger model, 2 of 7 pairs |

**The bug that no check noticed.** All 14 agents fixed it. Put back into their final programs, it was caught by the
checks they left behind in 14 of 14 cases, always by a new scenario. In seven of the eight programs that the smaller
model wrote with an explorer, exploration still could not find it, because the starting state had only one product.

## Earlier runs, not preregistered

- *Pilot*, four tasks on a payments program, 5 arms, smaller model: 20 of 20 correct, so it says nothing about
  correctness. Structured edits cost 35% more tokens than text in both languages.
- *From nothing*, eight algorithmic programs, smaller model: 24 of 24 correct. Output tokens relative to Python
  with tests: 1.90 before and 1.37 after a round of changes to the language that followed observed errors. The
  eight tasks before that round (16 of 16 correct, 2.08 times the tokens) had been used to find those errors.

## Corrections to the protocol, made afterwards

- *What the agents could see.* The protocol says that all agents can see part of the conversation in which this
  project was discussed. Their transcripts show that only the 16 pilot runs outside `python-tests` did. The 98 runs
  reported here did not.
- *A bug in our compiler.* The version under test silently dropped a loop over an expression such as `m[k] ?? []`
  when a name in it had no known type. We checked all 80 programs written in IFL: one contains such a loop, and it was
  written before the bug existed. No verdict is affected.
- *Reads outside the directory.* Eleven commands of six runs mention a path outside the run's directory. They read or
  listed the source of the tools and the runtime. None reached the tasks or the judge.
- *Stray calls.* The agents also had tools of the surrounding system that have nothing to do with the task. 56 of the
  130 runs of the smaller model called one, usually just before the closing report: 38 were refused, for example a
  message to a session called "placeholder", 14 only read a list of help pages, and one run set a reminder and deleted it
  again. The larger model made no such call. No run was affected, but later experiments tell agents not to do this.
- *An unexplained loss.* In `h1-ifl-edit-again` the tool's draft and history disappeared once during the run. The agent
  did the work again. We did not find the cause.

## Threats that remain

One author wrote both languages' guides, the tasks and the judge. Programs of about 200 lines, two models of one
vendor, one or two repetitions. The Python arms use our own library, in which effects, crashes and races are explicit;
that library carries most of our ideas and is not what agents would meet in ordinary Python.

## Judge the published programs again

```
git worktree add /tmp/ifl-5dd2e91 5dd2e91
IFL_LANG=/tmp/ifl-5dd2e91/lang python3 lang/experiments/maintenance/bench.py rejudge   # about 10 minutes, 4 processes
```

This gives the published verdict for 149 of 150 programs. The other, `p1-ifl-text-order_tasks`, is the one with the loop
that this commit's compiler drops; without `IFL_LANG`, so with the present version, it passes again.

## Added later: rules that were never enforced

Seven of the eight Python programs for `tickets` declared `FLOWS` in a wrong shape. Our library skipped it without a word, so their agents believed in a protection
that did not exist. The verdicts do not change, because the hidden judge does not rely on it. See [the scan for stuck rows](../stuck/RESULTS.md).

## Added later: what an independent review found

See [the review](../../docs/review/REPORT.md), part 2. It recomputed the tables and tried 17 stricter scenarios on all 98 programs, and no verdict changed. But:

- **The hidden judge accepts some wrong programs** on `tickets`, `overbook` and `prices`. None was found among the published ones.
- **`h2-ifl-edit-again` was right, though it counts as a failure.** The agent left its work as a draft, because an old test contradicted the task and the tool cannot edit tests. The judge accepts that draft.

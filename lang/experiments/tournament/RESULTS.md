# Tournament of notations: results

Protocol: [PROTOCOL.md](PROTOCOL.md), committed in 38b7e38 before the first run. All 60 planned runs are reported and none was repeated.
Final programs, verdicts, costs and closing reports are in `runs/`. `python3 analyse.py` prints the tables, and
`python3 ../runs.py rejudge tournament` judges the published programs again.

**Four of five notations end level with Python. The fifth, which leaves the steps to a search, is worse.** Functions over a database, typed
procedures, flat lines and event rules gave 10 or 11 correct changes of 12. That is what we expected: no notation beats Python here. What a program looks like
hardly mattered once every arm had the same model of the world, the same explorer and a guide of about a thousand words.

## Correct changes

| Arm | `returns` | `overbook` | `prices` | `again` | All | Smaller | Larger |
|---|---|---|---|---|---|---|---|
| `python` | 3/3 | 3/3 | 3/3 | 2/3 | **11/12** | 7/8 | 4/4 |
| `ifl` (not held out) | 3/3 | 3/3 | 3/3 | 2/3 | **11/12** | 7/8 | 4/4 |
| `cells` | 2/3 | 3/3 | 3/3 | 2/3 | **10/12** | 6/8 | 4/4 |
| `behaviours` | 3/3 | 3/3 | 3/3 | 2/3 | **11/12** | 7/8 | 4/4 |
| `goals` | 2/3 | 2/3 | 3/3 | 0/3 | **7/12** | 5/8 | 2/4 |

## Cost, mean of each run

| Arm | Output tokens, smaller | Context growth | Output tokens, larger | Context growth |
|---|---|---|---|---|
| `python` | 15,932 | 31,405 | 6,756 | 18,015 |
| `ifl` | 14,167 | 28,863 | 5,675 | 18,108 |
| `cells` | 14,428 | 28,451 | 4,802 | 17,298 |
| `behaviours` | 14,660 | 29,034 | 4,609 | 18,556 |
| `goals` | 18,048 | 33,183 | 6,987 | 23,156 |

We expected the rivals to cost more than Python. Three of them cost a little less with the smaller model and up to a third less with the larger
one (four runs in a cell, so only a hint). In the maintenance experiment `ifl` and Python cost the same.

## Why runs failed

| Run | Cause | Did the agent say so? |
|---|---|---|
| `python-again-2`, `cells-again-2`, `behaviours-again-1` | **The same mistake in three languages.** To stop `settle` from touching an order whose request is running, the agent marks the order. A crash leaves the mark, and nothing can move the order any more | The first two; the third did not notice |
| `ifl-again-1` | Does not look up whether the third request arrived | No |
| `cells-returns-1` | Deleted a function that nothing in the program used, but others call | Yes, as tidying up |
| `goals-again-1`, `-2`, `-3` | Not expressible: one operation cannot perform one effect twice. The author said so before the runs | Yes, all three |
| `goals-returns-2` | `settle` would not fit the search, and the agent left it out | Yes |
| `goals-overbook-3` | See below | No |

Wrong without knowing it: one run each in `ifl`, `cells`, `behaviours` and `goals`, none in `python`.

## What we learned

**What is not written can change.** In `goals-overbook-3` nobody touched the goals of `add_line`. After an unrelated change the search settled on another
way to reach them: a second line for the same product instead of a larger first one. All goals, tests and invariants held, and the tool listed no open choice, because the agent's new
starting state no longer had an open order with a line. The rule "one line per product" had been a habit of the old program and was written nowhere. When only the goals are the
program, every habit must become a goal, or the search must keep the old steps unless a goal forbids them. The tool does neither.

**A check can be missing in every notation at once.** All programs were checked by the same explorer, which looked for wrong states and not for states without a
way out. Three of the four failures outside `goals` that have to do with `again` are such dead ends, and so are two failures of the maintenance experiment. The flow of a
status already says that it may still change. Since this experiment the explorer uses that: a row is *stuck* if its flow allows a change and no two calls make one. See
[the check of stuck rows](../stuck/RESULTS.md).

## Threats

- `ifl` had its guide improved after agents did these tasks in it. The tasks were new to the other four.
- Twelve runs in an arm cannot show a small difference. They do not show that four notations are equal.
- One small program, about state and effects. Each rival is a few hours' work of one author.
- Deviations: every transcript starts with the same neutral sentence of the tool that ran the agents. 17 of 60 agents, all smaller, called a tool that they had been told not to
  use. We read every one of these calls: 9 messages or archive requests without a valid address, all refused; 6 reads of a help page; one empty document request, refused; one tool
  that does not exist. None had an effect.

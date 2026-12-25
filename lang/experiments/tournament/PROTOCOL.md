# Tournament of notations: protocol

Written and committed before any run. Results go to `RESULTS.md`, whatever they are.

## Question

Five answers to "what is a program?" share one execution model, one explorer and the same visible tests. When agents have to change
a program, does one of them lead to more correct changes, or cheaper ones?

| Arm | What a program is |
|---|---|
| `python` | functions over a small database |
| `ifl` | typed procedures with declared effects, edited as text |
| `cells` | flat, addressed, guarded lines without blocks |
| `behaviours` | rules that react to events, in no order |
| `goals` | only what must be true; a search finds the steps |

`python` and `ifl` are edited as text, because that did best in the maintenance experiment. The rivals have the tools that
their authors made. Every agent gets one guide, that of its notation.

## Tasks

Four of the held-out tasks of [the maintenance experiment](../maintenance/PROTOCOL.md), on the inventory program: `returns` (a new table,
a new effect, lost answers), `overbook` (relax a rule without breaking another under concurrency), `prices` (fix a value at the right
moment, everywhere), `again` (ask up to three times, never send twice). They are the harder ones, and not at the ceiling.

The authors of the three rivals have not seen the tasks. `ifl` had its guide improved after agents did these same tasks in it, so it
is **not** held out, and its result here is only a reference. `goals` cannot perform one effect twice in an operation, says its author, so we expect it to fail
`again`. We keep the task: what a notation cannot say is part of the answer.

Two runs with the smaller model and one with the larger for each arm and task: 5 × 4 × 3 = 60 runs.

## Measures

**Primary:** correct by hidden scenarios for new and kept behaviour and hidden rules under exploration.
Secondary: output tokens per run and per correct run, tool calls, and for each failure its cause: not expressible, given up, or wrong
without knowing it. A wrong program that the agent reports as finished is the worst outcome, so we count it apart.

There are twelve runs in an arm. That can show only large differences, such as half against all. We give counts, and will not call notations
equal because they do not differ here.

We expect: none is better than `python`. `goals` does well where concurrency is the trap (`overbook`) and fails `again`. `behaviours` does well at
`returns` and badly at `again`, which is a sequence. `cells` is like `ifl`. All rivals cost more tokens, because their checkers refuse more first tries.

## Known threats

- Every rival had one author, a model of the kind that takes part, and a few hours. A bad result can be a bad tool and not a bad idea.
- Notations differ in the size and quality of the guide. Sizes, with the description of the shared world: `python` 505 words, `cells` 1,108, `goals` 1,116,
  `ifl` 1,143, `behaviours` 1,181.
- Four tasks on one small program that is all about state and effects. This says nothing about algorithms or large programs.

The language, tools and guides are those of the commit that adds this file. Workspaces: `bench.py`.

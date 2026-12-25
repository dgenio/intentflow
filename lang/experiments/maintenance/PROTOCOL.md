# Held-out maintenance experiment: protocol

Written and committed before any run. The language, the tools and the tasks stay as they are until all runs
are done. Results go to `RESULTS.md`, whatever they are.

## Question

With the same model, the same information and the same time, do coding agents change programs more correctly,
or more cheaply, in this language than in Python? And if so, does that come from the language, from the way
of editing, or from the rules and the explorer, which Python can have too?

## Conditions ("arms")

| Arm | Program | Edits | Written rules and explorer |
|---|---|---|---|
| `python-tests` | Python | text | no, scenario tests only |
| `python-text` | Python | text | yes |
| `python-edit` | Python | by named entity, through a tool | yes |
| `ifl-text` | IFL | text | yes |
| `ifl-edit` | IFL | typed operations on the program graph | yes |

The Python arms use the same execution model as a library: tables, effects that can be lost, crashes and races,
and the same explorer. The base programs behave the same; the explorer visits the same 1,001 states in both.
Each agent gets a one-page guide to its arm, the program, its visible tests and the task.

## Tasks

Seven tasks on a program that was not used to develop the language: a new behaviour with a new external effect,
a deliberately changed rule, a change that affects history, a rename, a wish that conflicts with a rule, a bug
the checks do not notice, and one program written from nothing. The texts and hidden checks are withheld until
the runs are over, because other agents work in this repository. Their SHA-256:

- tasks: `34c2aea53ec31aa165908800a20d128b78ddec31a181545de18530a567159ef7`
- judge: `e61c360bbc917bf92e9dd205823b56a98afc8f8090dcb4d2a0d826226f199baf`

For every task, a reference solution in each language passes the hidden checks and the explorer.

## Runs

- Smaller model tier: 5 arms x 7 tasks x 2 = 70 runs.
- Larger model tier: `python-tests`, `python-text`, `ifl-text`, `ifl-edit` x 7 tasks x 1 = 28 runs.

Arms are mixed within each batch. Every run that starts is reported. A run is repeated only if the
infrastructure failed before the agent made its first edit, and that is reported too.

## Measures

**Primary: correct.** The final program passes all hidden scenarios for new behaviour, all for behaviour that had
to stay, and hidden rules during a bounded exploration with lost answers, crashes and races.

Secondary: which of these failed; output tokens; context growth; tool calls; wall-clock time; whether the agent's
own check was failing at the end; for the unnoticed bug, whether the agent's own checks catch it when it is put back.
Every transcript is searched for reads outside the run's directory.

## Comparisons, fixed in advance

1. Rules and explorer: `python-text` against `python-tests`.
2. Structured editing: `python-edit` against `python-text`, and `ifl-edit` against `ifl-text`.
3. Language: `ifl-text` against `python-text`.

Runs are paired by task and repetition. Correctness: exact sign test on the pairs that differ. Tokens: ratio of
totals, with a bootstrap interval over tasks. With 14 pairs, only large differences in correctness can be
detected; "no difference found" will not be reported as "equal".

We expect, from the pilot: structured editing costs more tokens than text (against our own hypothesis); the
language costs more tokens than Python; if there is a gain in correctness, comparison 1 explains most of it.

## Known threats

- The agents run as sub-agents of a session in which the goal of this project was discussed, and they can see part
  of that conversation. This holds for all arms.
- One author wrote the language, the Python library, the tasks and the judge.
- The Python arms use our own small library, not a mature framework.
- Two models from one vendor. Small programs (about 200 lines).

---

*Added after the runs:* the first threat is stated too broadly. The transcripts show that the agents of the 98 runs did
not see that conversation; see `RESULTS.md`. Nothing above this line was changed.

# IFL: an experimental language for programs that AI agents write and maintain

This directory asks one question: **do coding agents change programs more correctly, or more cheaply, in a language made
for them than in Python with equal tools and checks?**

So far the answer is **no**. Five experiments with coding agents, 272 runs, each laid down before it was run:

| Question | Answer |
|---|---|
| [Do agents change programs more correctly in it?](experiments/maintenance/RESULTS.md) (98 runs) | No. No better than Python with the same rules and explorer. With a smaller model fewer changes were right (21 of 28 against 41 of 42), but in the comparison fixed in advance that is 1 pair against 4, too few to call |
| [Can agents leave each other a useful new operation?](experiments/idioms/RESULTS.md) (54 runs) | Yes, also unasked, but in Python too. The library makes work in the language cheaper than without it, and never cheaper than Python without one |
| [Can a new agent finish what another began?](experiments/handoff/RESULTS.md) (24 runs) | Always, in both. An open decision was kept by 6 of 6 where the language has a hole, and by 2 of 6 in Python |
| [Do agents say what a task leaves open?](experiments/unsettled/RESULTS.md) (36 runs) | 21 of 24 times with only a line in the guide, 24 of 24 if the job says so in one sentence. A check that points at the choices did no better, and Python needs only a value for "undecided" |
| [Does another notation do better?](experiments/tournament/RESULTS.md) (60 runs) | No. Four of five are level, 10 or 11 correct of 12, Python among them. Writing only goals is worse, 7 of 12 |

What did help is not notation. Three notations shared one mistake because no check looked for it. [The explorer finds it now](experiments/stuck/RESULTS.md): 7 of 21 wrong programs that agents left, in every notation, with no false alarm on 150 right ones. We wrote that check after seeing such failures.

Below the language, without any language model ([results](machine/RESULTS.md)): the same 36 programs as stack code, register code, dataflow graphs and trees.

- No form is best at everything. Graphs beat registers when a blind search has to find new functions (22% against 15%) and lose when it has to repair real programs (55% against 86%). Trees lead in both.
- Compounds found automatically make stack code 27% smaller and 28% faster on families of programs they were not found on, and do not help the search at all.
- Fewer bytes are not fewer tokens: as assembly text the programs cost a language model 1.9 to 4.9 times the tokens of the source.
- We repeated the small pilot on binary instructions that led to this work. Its numbers come out exactly. Two of its four conclusions do not survive.

The language runs, but it is a research prototype. Do not build on it. An [independent review](docs/review/REPORT.md) found that its commit check accepts some programs that it should refuse. Those defects are open.

**Want to help?** [BACKLOG.md](BACKLOG.md) lists what is open, from an hour's work to a research question.

It is separate from IntentFlow v0 and shares no code with it ([ADR 0003](../docs/adr/0003-ai-native-language-track.md)).

## What it is

A small, general-purpose, typed language. Programs run without a model. What is less usual:

- **The program is a graph** with stable ids, changed through typed edits that are applied whole or not at all. Text is a
  view of it.
- **Effects can get lost.** Every action on the outside world may end as `unknown`, and the program must say what then.
- **Rules are explored.** `check` tries every short sequence of calls, with lost answers, crashes and other operations in
  between, and shows the shortest one that breaks a rule. This is testing within bounds, not proof.
- **Unfinished programs run.** `?name` marks an open decision. Evaluation goes as far as it can and reports what is missing.
- **A change can promise something**: "for equal weights the result is as before". A broken promise comes with a
  counterexample, and refused changes are kept.
- **Changes can be named and reused.** An idiom is a program that reads another program as tables and emits edits. It is
  checked each time it is applied and pinned to its version.

[SPEC.md](SPEC.md) defines it. [ifl/guide.md](ifl/guide.md) is the one page that agents get.

## Look at it in five minutes

Python 3.10 or later, no installation, no network, no model:

```
cd lang
python3 demo.py                          # a payment ledger, changed and broken on purpose
python3 examples/allocation/make.py      # an unfinished program, a refused change, its repair
```

[EVALUATE.md](EVALUATE.md) is a guided tour for someone who wants to find out what is wrong with it.

## What is where

| | |
|---|---|
| `ifl/` | the language: parser, checker, two execution engines, edits, explorer, command line, MCP server |
| `examples/` | payments, allocation, word counts, idioms, and an IFL interpreter written in IFL |
| `arena/` | the same programs in Python with the same explorer, and competing language designs |
| `machine/` | experiments below the language: three virtual machines, encodings, instructions found automatically, search and repair |
| `experiments/` | protocols, tasks, judges, raw results |
| `docs/` | prior work, and what it says against this project; [what can vary in a language for agents](docs/DESIGN-SPACE.md) |
| `CHECKPOINT.md` | what is unfinished, and the next command for each part |

```
python3 -m ifl -C examples/payments check
python3 -m pytest -q tests
```

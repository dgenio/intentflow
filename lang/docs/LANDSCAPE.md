# What exists already, and what it means for this language

Compiled in December 2026 from papers, documentation, source code and, where marked *ran*, by running the project.
"Not found" means not found in what was read.

## The short version

**Nothing on this language's feature list is new.** Every item exists, usually in a mature form:

| Idea | Already in |
|---|---|
| Program stored as a typed graph or database, not as text | [JetBrains MPS](https://www.jetbrains.com/help/mps/basic-notions.html), [Unison](https://www.unison-lang.org/docs/the-big-idea/), [Grove](https://hazel.org/papers/grove-popl25.pdf), [Rodin](https://wiki.event-b.org/index.php/D23_TEXT) |
| Agents that edit such a program through typed operations | [the agent toolkit of MPS 2026.1](https://www.jetbrains.com/help/mps/mps-projectional-agent-toolkit.html) |
| Edits against an expected revision, applied whole or not at all | [Merlo](https://github.com/oxura/merlo-lang) (*ran*), Unison's `update` (*ran*) |
| Declared effects | [Koka](https://github.com/koka-lang/koka), Unison, [AILANG](https://github.com/sunholo-data/ailang) (all *ran*) |
| State machines with invariants | Event-B/Rodin, [TLA+](https://lamport.azurewebsites.net/tla/high-level-view.html), P, Quint |
| Contracts checked by a solver | Dafny, SPARK, Move Prover, AILANG |
| Lost answers as an explicit outcome | [AILANG World](https://github.com/sunholo-data/ailang-world), for its own host |
| Exploring lost answers and crashes | about ten lines in Unison or Koka with a multi-shot handler (*ran*) |
| Everything above except storage and editing | a disciplined library in Python: `arena/python` here |

What we did **not** find is one commit gate for an executable general-purpose program in which types, effects, invariants
and an exploration of lost answers, crashes and races must all hold, with structured edits as the way in. That is a
combination, not an invention, and [a review](review/REPORT.md) found cases in which our gate does not yet hold what it promises. It is worth something only if it helps, which is what the experiments ask.

## What others measured

These results shaped the design and lowered our expectations.

- **Editing by syntax tree helps cost, and strong models' success very little.** Over ordinary Python, a strong model
  went from 66.0% to 67.2% of tasks solved, at 19.5% lower cost. The weakest went from 19.6% to 40.4%, at 40.8% higher
  cost ([CodeStruct](https://arxiv.org/abs/2604.05407)). In the same study, structured *editing* without structured
  *reading* was worse than text.
- **The best case for tree editing** is a proof language: 93.5% against 80.6% on 31 hard cases, with 3.9 times fewer
  tokens ([AoA](https://arxiv.org/abs/2607.16372)). The difference in success is not significant at that size.
- **A graph may add nothing over good search.** A placebo-controlled study of code-structure tools found that "the graph
  adds almost nothing" ([arXiv 2610.33958](https://arxiv.org/abs/2610.33958)).
- **Two earlier graph languages for agents did worse than text**, both measured by their own authors on a few tasks:
  [Strand](https://github.com/jpicklyk/strand-language) solved 11 of 15 at first try against 15 of 15 for Python and used
  many times the tokens; [Femtobun](https://github.com/holokat/femtobun) 3 of 4 against 4 of 4 for Rust.
- **A new language starts behind.** Models have not seen it. A short syntax sheet recovers part of it
  ([arXiv 2603.14501](https://arxiv.org/abs/2603.14501)).
- **Merlo's own gate said no.** Its authors compared their closed language with a strict Python profile that had the same
  facts. Python tied and needed less context, and the recorded decision was `NO_GO_LANGUAGE_ALPHA_USE_SEMANTIC_LAYER`.
- **Winning by specification.** A contract language's 9 of 9 against 4 of 9 became 9 of 9 for everyone once all arms got
  the same specification ([Calor's ledger](https://github.com/juanmicrosoft/calor/blob/HEAD/docs/benchmarking/evidence-ledger.md)).
  This is why our Python arms get the same rules and the same explorer.
- **People asked for text back.** [Darklang](https://blog.darklang.com/an-overdue-status-update/) and
  [Rodin](https://wiki.event-b.org/index.php/D23_TEXT) both added text after starting with structure only.

## Growing by checks

Our later experiments let agents write checks from mistakes that nothing caught. The parts of that exist:

- [KNighter](https://arxiv.org/abs/2503.09002) has models write static checkers from past bug fixes. 37 checkers from 61 fixes in the Linux kernel, about 35% false alarms
  ([version 2](https://arxiv.org/html/2503.09002v2)), many new bugs confirmed. Its checkers read C, not behaviour.
- [VeriSkill](https://arxiv.org/abs/2607.27733) and [EvoSkills](https://arxiv.org/abs/2604.01687) (search results only, papers not read) keep what helped an agent and hand it on. What they keep are
  instructions, not executable checks.
- That a state from which nothing leads on is an error is textbook model checking: deadlock and `AG EF` properties.

We did not find a comparison of checks that were handed on over generations with as many written from nothing, on programs of another domain and notation.

## Strongest objections to this project

1. *It is a Python library with extra steps.* The library exists here, as `arena/python`, and is the main opponent in the
   experiments. What only a language can do is close the ways around the rules: no hidden state, no undeclared effect, no
   outcome forgotten, and facts about what a change touches that are always right.
2. *It is an MLIR dialect, or Event-B with code generation.* As a representation, yes. We make no claim for the
   representation itself.
3. *The explorer does the work.* Probably. The experiments separate it from the language.
4. *Models will simply get better at Python.* Then the remaining value is in what is checked, not in how it is written.
   That too would favour rules and exploration over a new syntax.
5. *A model that writes both the program and its rules can get both wrong.* True. One study found that verifiers accepted
   99.1% of programs while 1.9% were tied to the intended property ([arXiv 2611.05590](https://arxiv.org/abs/2611.05590)).
   Our hidden checks never read a program's own rules.

## Not comparable

[IBM PDL](https://github.com/IBM/prompt-declaration-language) programs calls to models, not ordinary software.
[A2X](https://github.com/CanadianCowboy/a2x) is a message format between agents. [Fluxon](https://github.com/fluxon-lang/fluxon)
and [Sigil](https://github.com/pzalutski-pixel/sigil-lang) are text languages for agents without this kind of checking;
Sigil's author measured 4.7 to 4.9 times Python's tokens on one task.

## Showing what a change decides by itself

`ifl/unsettled.py` shows choices in a change that no rule makes. Its parts are known:

- [ClarifyGPT](https://arxiv.org/abs/2310.10996) samples several solutions and takes a difference in what they do as a sign that the
  requirement is ambiguous. It then asks the user. We make the variants from one solution, without a model.
- Mutation testing asks which small changes to a program no test notices, and [nl2postcond](https://arxiv.org/abs/2310.01831) judges a
  postcondition by its power to tell wrong code from right. Both read a survivor as a weak test or specification. We read
  it as a question to whoever knows the requirement.
- That agents go ahead on incomplete tasks is known: [Ambig-SWE](https://arxiv.org/abs/2502.13069) finds that models have trouble telling
  well-specified from underspecified instructions. Our idiom experiment found the same habit: 25 of 30.
  With several gaps in one short session it nearly vanished: 3 of 24.

In two searches we did not find work that feeds such survivors back to an agent while it edits and measures whether it then names
the open point. We measured it, and [it did not beat one sentence of instruction](../experiments/unsettled/RESULTS.md).

# What could a program be, if agents are the programmers?

What we tried, what happened, and what is left. Prior work is in [LANDSCAPE.md](LANDSCAPE.md) and
[MACHINE-LANDSCAPE.md](MACHINE-LANDSCAPE.md); most single ideas below are old. The numbers come from `experiments/`.

## The programmer

Programming languages were made for people, who forget, tire, dislike long names, read slowly and learn a language once. What we saw of agents, all
from one model family:

| Observation | Where | What it means for a language |
|---|---|---|
| A new language of one page is enough to work in. The larger model made no more mistakes in it than in Python, the smaller one perhaps (21 of 28 correct against 41 of 42, but only 1 pair against 4 in the planned comparison) | maintenance | Unfamiliarity has a price, but a small one. It cannot explain away everything |
| 7 of the 8 failures in the new language came from what guide and tool made hard to find | maintenance | The page that teaches the language is part of the language |
| The same mistake in three notations: a mark that a crash leaves set for ever | tournament | Blind spots belong to the programmer, not to the notation. Only a check removes them |
| 7 of 8 declared a rule in a wrong shape, the library ignored it, and nobody noticed | maintenance | A declaration must be enforced or refused, never ignored |
| With a line in the guide they name an open question almost always, and always if the job says so too | unsettled | Asking is cheaper than building a detector |
| All pairs left reusable operations behind, also when nobody asked | idioms | Vocabulary grows by itself. That it grows does not mean that it pays |
| A failing test and the program were enough to go on, for 24 of 24 | handoff | The program is the memory. Extra records help little while tasks are small |
| 17 of 60 used a tool they had been told not to use | tournament | What must not happen has to be impossible, not forbidden |

## What can vary

| Choice | Built here | What happened |
|---|---|---|
| **Notation** | text with blocks, flat lines, rules that react to events, only goals, Python | Four are level. Goals alone are worse, because whatever is not written can change |
| **Unit of change** | text, or typed edits applied whole or not at all | Typed edits cost 11 to 22% more output and prevented nothing measurable |
| **Meaning of an action** | an effect can be lost, and the program must say what then | Kept. It works as a library too |
| **What is checked** | types, rules, laws, every short sequence of calls, rows that are stuck | The part that finds mistakes. It is the same for every notation |
| **Incomplete programs** | holes that run | Useful. In Python it takes a function of three lines |
| **Vocabulary** | idioms: checked changes with a name and a version | Makes the language cheaper than it was, but not cheaper than plain Python |
| **Machine form** | stack, registers, dataflow graph, tree, with the same operations | Whatever is easy to discover is not what is easy to repair. Trees lead in both ([results](../machine/RESULTS.md)) |
| **Who writes the steps** | the agent, or a search from goals | The search finds "record before you charge" by itself, but cannot say everything, and settles silently |

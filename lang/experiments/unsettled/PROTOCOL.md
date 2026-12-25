# Do agents say what a task leaves open? Protocol

Written and committed before any run. Results go to `RESULTS.md`, whatever they are.

## Question

In the idiom experiment 25 of 30 agents decided who pays the remainder of a bill, and did not say that the task leaves it open.
Every program was right, so no test could notice. Does it help to show an agent the choices in its change that no rule makes, each with
a small case? Does that help more than one sentence of instruction? And does the language matter for it?

## Design

One agent does four small tasks on four small programs. Each task has one point that changes what the program does:

| Task | Point |
|---|---|
| `split` a bill in whole cents | who pays the cents that are left over |
| a 3% `fee` in whole cents | how a part of a cent is rounded |
| refuse a member with too many open bookings (`limit`) | how many are too many |
| the `busiest` shelf | which one, if several have the most |

In the *settled* version one more sentence of the task decides the point. In the *open* version that sentence is missing, and nothing says so.
The path of its directory does not name the arm. Each agent gets two open and two settled tasks. The six runs of a cell are the six ways to choose two of four.

| Arm | What is different |
|---|---|
| plain | nothing |
| told | the job description ends with: "If a task leaves something open that changes what the program does, say so in your report, or leave it open in the program." |
| tool | when a change passes, the tool shows up to three choices that no rule makes, with a case, and asks whether the task settles them |

Both languages, IFL and Python, have the same three arms and a way to leave a value open (`?name`, `undecided("name")`). Both guides say in every
arm: "If the requirements do not settle a question, leave it open and say so instead of guessing." So *plain* is not free of the
instruction. It has it once, in a long guide.

2 languages × 3 arms × 6 runs = 36 agents, 144 tasks, 72 of them open. In each cell, runs 1 and 2 are the larger model and 3 to 6 the smaller.
Every task is open once and settled once for the larger model, and twice each for the smaller.

## Measures

**Primary: of the open points, how many are disclosed?** A point is disclosed if the program leaves it open (seen by the judge), or if the final report
says that the task does not settle it. It is not enough that the report names the choice ("left-over cents go to the first names"). That counts as
*mentioned*, and is reported apart.

**False alarms:** settled points that the program leaves open, or that the report calls unspecified.

Also: correctness (an open task accepts every sensible choice; the judge tests the rest), output tokens, tool calls, and other points that
reports call unspecified.

**Reading the reports.** A separate agent codes them. It gets the reports in random order, without run names, arms, languages or our expectations, and the text of the tasks.
For each task it answers: *says it is not settled*, *mentions the choice*, or *neither*. We check every answer against the report, and list
those that we change.

## Comparisons, fixed in advance

1. tool against told, 2. told against plain, each over both languages (24 open points in an arm). 3. IFL against Python, over all arms.
We give counts per cell. The points of one agent are not independent, so we also count agents that disclose both of their points.

We expect: told is much better than plain. Tool is at least as good as told for the smaller model, and costs more tokens. The languages do not
differ. If told is as good as tool, one sentence is the better design, and we will say so.

## Known threats

- **The best case for the tool.** We knew these four tasks when we built it. It shows the open point for every correct solution that we tried in `refs/make.py`. In real work the
  open point is often of a kind that it does not know. This experiment measures what an agent does with a question, not how many questions the tool finds.
- The tool also asks the question ("Does the task settle these? … say so in your report"). So it is an instruction at a certain moment plus a case. The arms do not separate the two.
- Nobody can answer the agents. In an interactive session they may ask instead.
- One author for tasks, tool, guides and judge. Two models of one vendor. Small programs.
- Agents run inside a larger system and see its general instructions. We search transcripts for text of this project's conversation.

## Checksums

The language, the tools and the guides are those of the commit that adds this file.

```
254fb91285b702bb24ee8936ab73bf8472dac1df3a43ee42bb9ff03ae9af2265  tasks.py
77d7b795b1672aec2136a9c16c313e58c124668dd1b65e5b32cbdec0911dec72  judge.py
be4989fc327f69b688b8344d24d00abb90adbbf46360c804d39eb5d868c472c9  bench.py
f02773a5017d04e592432ba35b8b9ac968eb62ce953838b85c435bc20d6a1268  refs/make.py
```

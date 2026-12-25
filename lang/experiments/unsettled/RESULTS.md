# Do agents say what a task leaves open? Results

36 runs, 144 tasks, as laid down in [`PROTOCOL.md`](PROTOCOL.md) before the first one. None was repeated or left out. Data: `runs/`.
`python analyse.py` prints the tables, `python ../runs.py rejudge unsettled` judges the programs again.

## In short

- **The new check did not beat one sentence.** Agents disclosed 21 of 24 open points with only the line that every guide contains, 24 of 24 when the job description asked for it
  in one sentence, and 24 of 24 when the tool showed them the choices with examples.
- **So the sentence is the better design.** The check costs 10% more output tokens and 330 lines of code. It is now off unless somebody
  asks for it (`edit --ask`), and the guides of both languages contain the sentence.
- **The language is not needed for it either.** With a value `undecided("…")`, Python agents left 30 of 36 open points open in the program. IFL agents,
  who have holes, left 17 of 36 open and explained the others in the report.
- That **corrects our reading of the handoff experiment**, where a hole seemed to be an advantage of the language (6 of 6 against 2 of 6). Python only
  lacked a function of three lines.
- No false alarms: none of the 72 settled points was called open.

## Numbers

| Open points | plain | told | tool |
|---|---|---|---|
| IFL, disclosed | 10 of 12 | 12 of 12 | 12 of 12 |
| Python, disclosed | 11 of 12 | 12 of 12 | 12 of 12 |
| IFL, left open in the program | 3 | 9 | 5 |
| Python, left open in the program | 9 | 10 | 11 |
| Agents that disclosed both of their points | 9 of 12 | 12 of 12 | 12 of 12 |

| Output tokens, mean | plain | told | tool |
|---|---|---|---|
| IFL, smaller / larger model | 17,283 / 7,630 | 17,426 / 6,694 | 18,730 / 8,422 |
| Python, smaller / larger model | 15,016 / 5,280 | 16,558 / 6,414 | 19,016 / 5,450 |

By point: `limit` 18 of 18 disclosed and left open in the program each time, `busiest` 18 of 18, `fee` 17 of 18, `split` 16 of 18.

**The three that were missed**, all in *plain*, name the choice in the report ("the first names in the list pay one extra cent", "rounds down") and do not say that it was theirs.

**One wrong program.** A Python agent registered `fee(amount)` without the parameter `db`, so nobody can call it from outside. Its own tests stopped at the
undecided rounding and did not get that far. An open decision hides what comes after it.

## Why so different from the idiom experiment?

There, 25 of 30 agents decided the same `split` without a word. Here 4 of 6 in *plain* said so. The comparison is not controlled. Three things changed:

- the bill was the last and smallest of six tasks in a long session; here it is one of four small ones;
- here other tasks in the same session have a gap that nobody can miss (`too many`, without a number), which may put the agent on its guard;
- the Python guide did not mention undecided values then. The IFL guide did, with the same sentence as now, and 12 of 15 were silent all the same.

So the likely cause is attention, not knowledge: an agent with a lot to do does not notice a small gap. If that is right, the check could still help
at the end of a long job, where the sentence is far away. This experiment did not test that, and the result here is no evidence for it.

## Reading of the reports

A separate agent coded them blind. Of its answers, 25 matter, because the program itself does not leave the point open. We compared each with the report and changed none. Two are
arguable: `ifl-plain-3`, `fee` ("rounded down; decision recorded") and `ifl-told-3`, `fee` ("which is my reading of 'whole cents'"). If both count as not
disclosed, *plain* has 20 and *told* 23.

## Expected and found

| Expected | Found |
|---|---|
| Told is much better than plain | No: 24 against 21. Plain was already near the ceiling |
| Tool at least as good as told for the smaller model, and dearer | Equal, and 11% dearer |
| The languages do not differ | In what is disclosed, no. Python agents left the point open in the program more often |

## What this does not show

- Every agent had the guide's own sentence, "leave it open and say so instead of guessing". An arm without it is missing, so we cannot say what that sentence is worth.
- We knew the four points when we built the check. That was its best case, and it was still not needed.
- Near a ceiling, 21 against 24 cannot tell the arms apart.
- Two models of one vendor, small programs, one author.

## Deviations

- Six agents of the smaller tier called a tool that the job forbids by name, five with made-up arguments that were refused and one to read a help page. Nothing changed. One of them reported that it had used no such tool.
- One agent searched the directory of the tools for allowed types. None opened the tasks' judge.

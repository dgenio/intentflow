# Can agents leave a useful abstraction behind? Results

54 runs, as laid down in [`PROTOCOL.md`](PROTOCOL.md) before the first one. None was repeated or left out. Data:
`runs/results.jsonl`, the final programs in `runs/programs.jsonl`; `python ../runs.py rejudge idioms` judges them again.

## In short

- **All twelve pairs left a reusable change, also the six that were not asked to.** Later agents used it, combined it, did not
  use it where it did no good, and noticed where it did not fit.
- **It did not make anybody more correct**, because everybody was already correct: 226 of 228 tasks. The other two were left
  open on purpose (below). These tasks cannot show a gain in correctness.
- **In the language the library saved the larger model a third of its output. In Python it saved nothing.** But Python
  *without* a library was still the cheapest of the four. The library only made up for what the language costs extra.
- So the central claim, that a language in which agents can define their own changes gives them an advantage, is **not
  supported** by this experiment.

## Numbers

Output tokens per agent, three groups per cell. Later agents do six tasks, discoverers two.

| | IFL | | Python | |
|---|---|---|---|---|
| **Later agent, larger tier** | | | | |
| with library (invited) | 10,120 · 9,363 · 11,609 | mean 10,364 | 10,463 · 10,949 · 12,467 | mean 11,293 |
| no library | 13,036 · 13,818 · 18,679 | mean 15,178 | 8,919 · 8,354 · 10,605 | mean **9,293** |
| **Later agent, smaller tier** | | | | |
| with library (invited) | 40,916 · 39,500 · 39,113 | mean 39,843 | 39,306 · 41,563 · 36,949 | mean 39,273 |
| with library (spontaneous) | 30,730 · 41,328 · 32,513 | mean 34,857 | 27,515 · 23,407 · 29,168 | mean **26,697** |
| no library | 34,047 · 41,250 · 39,677 | mean 38,325 | 23,341 · 24,920 · 34,924 | mean 27,728 |
| **Discovery, both agents together** | | | | |
| invited | 18,072 · 17,620 · 26,848 | mean 20,847 | 14,514 · 15,746 · 13,868 | mean 14,709 |
| spontaneous | 16,403 · 19,201 · 19,225 | mean 18,276 | 9,868 · 8,418 · 10,490 | mean 9,592 |

Correct tasks: 48 of 48 in discovery, 72 of 72 for the larger later agents, 106 of 108 for the smaller ones (IFL 52 of 54, Python 54 of 54).

**1. Library or none, within a language.** Larger tier, IFL: 32% fewer tokens with a library, and the ranges do not overlap. Python:
22% more. Smaller tier: with an invited library 4% more in IFL and 42% more in Python; with a spontaneous one 9% and 4% less, which
is within the spread. The invited libraries are larger (IFL 111 to 174 lines with notes, Python 104 to 188; spontaneous 99 to
134 and 32 to 45), and the smaller agents that got them wrote more tests and scripts. They were no more correct for it.

**2. Spontaneous or invited.** 6 of 6 and 6 of 6. We had expected fewer without the invitation. An empty file with the name
`library` is probably invitation enough, so this is no evidence that agents abstract without any cue.

**3. IFL or Python.** The saving from a library is larger in IFL because there was more to save: finding every assignment and adding the
table, the row and the invariant takes more writing in IFL than in Python, where the same change is a one-line helper or a decorator.

**Break-even.** An IFL library saved a larger agent about 4,800 tokens. Discovery took 20,800, but that includes doing four tasks. So it
is repaid after at most four or five later agents of the larger tier. In Python it was never repaid, nor for the smaller tier in either language. Set against
Python without a library, it is not repaid in IFL either.

## What the agents did

- **Apply and combine** (tasks 1 to 3): 11 of 12 libraries have both changes; one Python group kept "history" as a recipe in the notes. The
  18 later agents with a library used it in tasks 2, 3 and 4 without exception, and in task 1 with three exceptions: one had a library without that change, two
  wrote it by hand because the visits of the clinic have no single initial status.
- **Refuse** (task 4): nobody applied "repeat" to an operation that did not need it, with a library or without. 30 of 30.
- **Adapt** (task 5): everybody noticed that the library's "repeat" would mix up patients. 30 of 30. Of the six larger agents with a library, four extended
  it (`once_per`, `request_once_per`) and two wrote the change by hand. All smaller agents wrote it by hand and left the library alone.
- **Improve what they found**: "history" from the gym was wrong for the wallet, where a transfer may start as `held`. Most second agents
  extended the library for that, in both languages. This is the one place where the kind of evolution we hoped for can be seen, and it is as
  visible in Python.
- **Abstract by themselves**: without a library, all six larger agents built their own on the way and used it in the later tasks. None of the
  six smaller ones did. The language made no difference to this.
- **Test the tests**: three smaller Python agents broke their programs on purpose to see the rules fail. Two of them had
  libraries whose notes advise it. The third had not, so we cannot say that the advice was handed on.

## The unspecified remainder (task 6)

"Split a bill in whole cents": the task does not say who pays the cent that is left over.

| | left open | decided, and said that it was open | decided, did not say so |
|---|---|---|---|
| IFL (15) | 2 | 1 | 12 |
| Python (15) | 0 | 2 | 13 |

Counted from the final reports and, in IFL, from the notes in the program, by the author. Most reports state the rule that was chosen
("the first names pay"), without saying that somebody else should have chosen it.

The judge counts the two open holes as failures, as the protocol implies ("a program must be in its final state"). One can also
say that these two were the best answers. We give both: 226 of 228, or 228 of 228.

The language has holes, and its guide says to leave open what nobody decided. That was not enough: **a hole keeps an open question once
somebody sees it, but nothing in the language helps to see it.** The checker could have
found out, because every order of the names passes the laws that the agents wrote. It does not look.

## What this does not show

- Nothing about harder changes. A change that agents get right in every case cannot show whether an abstraction makes them more reliable.
- Three groups per cell. Only the difference for the larger tier in IFL is clear of the spread.
- The changes were chosen by the author because they suit reuse, and both have a known short solution in Python (a decorator).
- The unit of cost is output tokens. Later IFL agents also read more: about 42,000 tokens of new context for the larger tier with a library, against 31,000 in Python.

## Deviations

- Three IFL agents read code of the tools, which they had been told not to open: `ifl-2-c` and `ifl-7-c` looked up whether tests are part of
  a revision, `ifl-7-d` read the implementation of idioms. Two more listed the directory. We found no read of the reference solutions, the
  hidden checks or another run.
- Three smaller agents called a tool for messages or reports that is not part of the job. The calls failed.
- Three verdicts were first taken while agents were still working. All runs were judged again after the last one had finished.

## What follows for the language

1. A seed call without the new argument crashed the checker. Five of twelve discoverers ran into it. Fixed in `3aaed80`.
2. **Show what the checks leave open.** The next version should look for other versions of a changed function that pass everything and differ
   on some input, and show one. That is the only failure that this experiment found often, 25 times in 30, and in both languages.
3. The language is dearer to write than Python for these changes, by 60% without a library. Idioms take that away. They do not go below Python.

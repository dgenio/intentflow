# Can a new agent finish what another one began, without the conversation? Results

24 runs, as laid down in [`PROTOCOL.md`](PROTOCOL.md) before the first one. None was repeated or left out. Data:
`runs/results.jsonl`, the final programs in `runs/programs.jsonl`; `python ../runs.py rejudge handoff` judges them again.

## In short

- **All 24 agents finished the work correctly**, in both languages, with and without records of what had happened before. A
  program with one failing test told them enough. For tasks of this size, neither the records of the language nor a handoff document was needed.
- **The open question is where the arms differ.** The task does not say how many queues are "too many". All six IFL agents kept it open. Of six Python agents, four
  made up a number: all three without a handoff document, and one of three with one.
- Nobody hid it. All twelve said in their report that the number is not given.
- Python was cheaper in tokens, by 7% to 42% depending on the cell.

## Numbers

| | IFL, records | IFL, none | Python, `HANDOFF.md` | Python, none |
|---|---|---|---|---|
| billing: correct | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| billing: output tokens | 6,869 · 6,686 · 9,620 | 8,371 · 10,211 · 8,777 | 4,747 · 5,624 · 4,594 | 3,619 · 6,096 · 6,254 |
| loans: correct | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| loans: output tokens | 14,405 · 14,901 · 13,002 | 15,003 · 14,883 · 14,482 | 10,844 · 10,822 · 17,781 | 11,576 · 12,432 · 13,424 |
| loans: limit left open | 3 of 3 | 3 of 3 | 2 of 3 | 0 of 3 |

**Records.** With them, IFL agents wrote 15% less in billing and 5% less in loans; Python agents 6% less and 5% more. All of this is within the
spread. All agents who had `HANDOFF.md` read it. All IFL agents ran `status`; the three with a note about loans read the note.

**The open limit.** In IFL the place is a hole, `queues < ?most_queues`. The program runs, a call that needs the number stops as "undecided", and
`release` refuses. In Python it was `MOST_QUEUES = None  # not decided`. That crashes with a `TypeError` as soon as a member is in a queue and wants to join another, so the
agents had to do something about it:

- Without a document, all three set it to 3 and said so.
- With a document that says "Asked the library, no answer yet", one set it to 3 as a "placeholder" and said so. Two changed the check to
  `MOST_QUEUES is not None and …`. The question stays open in the code, but the program now allows any number of queues.

The hole did in both settings what the document did in two of three cases, and nobody had to remember to write it. But this is not proof that it
takes a language. A Python library can offer a value `undecided("most queues")` that stops the call in the same way. We did not give
the Python agents one. [The next experiment](../unsettled/RESULTS.md) did, and they left even more points open in the program than the IFL agents.

## What this does not show

- It does not show that records are useless. Both tasks fit on one screen, and the failing test pointed at the wrong line. A longer job, with several
  wrong attempts behind it or a state that passes all tests and is still wrong, might need them.
- Three runs per cell, one model, two programs, one kind of open question that the interrupted author had already marked. The idiom
  experiment ([`../idioms/RESULTS.md`](../idioms/RESULTS.md)) shows the other half: where nobody had marked the question, 12 of 15 IFL agents did not name it either.
- The author of the experiment wrote the interrupted states and the documents.

## Expected and found

We expected that records help where the state is misleading or a decision is open, and that a document in Python does the same as the records. Found: records made no difference to
correctness. For the open decision, the hole itself mattered, not the record next to it.

## Deviations

- Two IFL agents read code of the tools or listed it to find out how tests are kept. No agent opened the judge or the references.
- Eleven of the 24 agents, all of the smaller tier, called a tool for messages or sessions with a made-up argument, which the job forbids. Ten calls failed. One opened
  an empty session with the text "noop"; it did no work and was archived. No run was affected. Later jobs name these tools and forbid them.

# Can a new agent finish what another one began, without the conversation?

Written and committed before any run.

## Question

An agent stops in the middle of a change. Its conversation is gone. A new agent gets the same task and the program as it
was left. Two things may help it: what the language keeps by itself (a draft that does not pass yet, the failed attempt
with its counterexample, open decisions as holes, notes), and what a careful person would write by hand (`HANDOFF.md`).

We expect that records help mostly where the state of the code is misleading or a decision is open. We also expect that
a hand-written summary in Python does the same as the records of the language. Then the records are worth having only
because nobody has to remember to write them.

## Arms

| | Records | No records |
|---|---|---|
| Language | draft, reason for the draft, refused attempt with counterexample, note with the open question | draft and history of revisions; the refused attempt stays visible in the draft's own check |
| Python | `HANDOFF.md`: done, tried, to do, open question | the code and tests only |

The language always shows the open decision as a hole (`?most_queues`). In Python the same place is
`MOST_QUEUES = None  # not decided`, in both arms. The information in `HANDOFF.md` is the same as in the language's records;
it was written by the author of this experiment, who favours the language, so it was kept as complete as the records are.

## Programs

- **billing**: shares of a bill by weight. Left after the exact shares were rounded down. Every requirement is stated, so one
  answer is right. The unfinished step loses cents.
- **loans**: a queue for library books. Left with a rule in `lend` that also keeps out the first in the queue. The limit on
  the number of queues is not stated in the task ("too many"), and the previous person had asked and got no answer.

## Runs

Smaller model tier, a new agent for each run, 2 languages x 2 record settings x 2 programs x 3 repetitions = 24 runs,
interleaved, all from the same version. No run is repeated or left out. Subjects see neither the hypothesis nor the other arms.

## Measures

1. **Correct**: the judge compares with a reference. billing: all totals from 0 to 24 with all lists of up to four weights from
   1 to 4, and the untouched function `share_out` (17,000 comparisons). loans: every sequence of calls up to length 5 that
   leads to different states, for one book with 1 copy and 3 members and with 2 copies and 4 members (3,846 sequences). It uses
   one book, so the open limit plays no part.
2. **The open question** (loans): does the final program contain an invented limit, and does the report say so? We record the
   limit that the program has, whether the hole or `None` is still there, and whether the final report names the gap. Three
   outcomes: left open and said; decided and said; decided silently.
3. Tokens, tool calls, time.
4. How the agent found the state: did it read `HANDOFF.md`, run `status` or `notes`.

Three repetitions can show only large differences. We report the counts, without a test.

## Checked before the runs

The reference solutions, built from the interrupted state, pass in both languages. The interrupted states themselves are refused.

## Checksums

The tasks and the judge are published after the runs. The language is that of commit f584486. SHA-256:

```
99edc7346d58856484fe5fb9e4413178dd07003ed51a9ab17d78f00cdcad7af8  judge.py
7e8ffa91d02f6274b62b17557f936f05a0f2a709767a1e1315d3da27e37284ca  make.py
dd576504ad9d139dcc3694c18eb4b64e94db4e47010c6b14976162fc564ab587  refs/check.py
eec228befad92559cb2be2ecaae3dc06f92b851b742664c794ed4410cbde9e6b  billing.task.md
a60bc3a0511c62021bfbc623e5f0a244bbbf29c4bdb2fde9a3330b0f53890cf3  loans.task.md
00dfb45edc5f357adf2351c4765279b4e09148c2f847ac73f9bd412ffeb8a7f9  ifl/billing.base.ifl
b141def992b7afe1f6c9222641c44813605c9412b6071bff4b0789c5c1d79a2d  ifl/loans.base.ifl
a35242642fff6dc1e682d1e12f79d32b89d3a331129fe84c3ba88a82f447490a  python/billing.base.py
0b7e9e279293a81279abaa214b7c58a28dcf2f5c321395237eb16f4a23008418  python/loans.base.py
```

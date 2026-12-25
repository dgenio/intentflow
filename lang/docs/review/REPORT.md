# Adversarial review of `lang/`

> By an independent agent that had not worked on the language, on commit 9edd6e3, 2026-12-25. It was asked to find what is wrong, not to be fair. The text is its own; only paths were adapted. We confirmed
> 1.1(a) and 1.2 ourselves and did not check the rest. **The defects are open**: see [BACKLOG.md](../../BACKLOG.md). The claims in part 2D are corrected. 2D.4 and 2D.5 were true of the commit
> it read and are settled: the tournament's results and `machine/` are in the repository now.

Testing was stopped early on request. Everything under "Findings" was run and seen, on an unmodified copy (Python 3.13.18). Suspicions and gaps are listed
separately at the end. Paths and line numbers are relative to `lang/`; `lang/` itself was not changed.

To repeat: `cd docs/review && python3 a1.py` (also `a2 a3 a4 a5b a6 a7 a8 a10 a11 a13`). Each prints commands and output. (`a3.py` stops at its section 16 because of a mistake of mine; `a4.py` has that section.)
Outputs are copied and shortened.

# Part 1. Language and tools

## High: the commit gate says yes when it should say no

### 1.1 `edit` commits a program whose own `check` fails
SPEC 8: "Only what a change can affect is explored again ... Randomised tests compare it with checking everything."

(a) `a1.py` §2
```
table T { a: int = 0 }
operation make() { insert T {} }

$ ifl edit   add / invariant nonsense: 1 == 2
exploration: nothing that this change can affect
committed revision e927e5aa            [exit 0]
$ ifl check
exploration: VIOLATED nonsense / 1. make()      [exit 1]
```
(b) `a1.py` §3
```
enum S { open, closed }
law two(s: S): s == open or s == closed

$ ifl edit   add-value S third
committed revision 2ccdf85a            [exit 0]
$ ifl check
BROKEN two at (s: "third")             [exit 1]
```
(c) `a2.py` §4: `assign` sets `t.n = 2`; `spin` runs `while i != t.n { i += 1 }` from 0. `set assign/s1 2 => -1` is committed (f7df92ab, "no violation in 7 states"); then `check`:
"VIOLATED internal error did not finish within the step budget".

Causes: (a, c) `ifl/check.py:992 slice_for` finds operations only through fields that invariants read; (b) `ifl/project.py:498` reruns a law only if it or something it *calls* changed, not its types.
The project's test (`tests/test_checking.py`, from line 91) changes only statements, in one program, and tests `slice_for` alone.

### 1.2 `rename` changes what a program computes, and commits it
`a3.py` §11b. SPEC 1: "Renaming changes the name and every use of it".
```
enum Status { open, closed }
fn done(s: Status) -> bool { return s == closed }

$ ifl call done '{"s":"open"}'         false
$ ifl edit   rename done.s closed
  ~ s1: return s == closed  =>  return closed == closed
committed revision c796cee2            [exit 0]
$ ifl call done '{"closed":"open"}'    true
```
`rename Order orders` likewise turns `len(orders) + len(Order)` into `len(orders) + len(orders)` (§11c).
Cause: `ifl/edit.py:337 _rename` and `ifl/check.py:458 bind` do not check for a clash with a variant or table. No "behaviour" line appears, because functions whose parameter names changed are not compared (`project.py`, `differences`).

### 1.3 `check` and `release` pass a program whose own test breaks its own invariant
`a4.py` §16. `invariant never_negative: all t in T: t.n >= 0`; the test calls `bump(T-1, -5)` and expects `T-1.n == -5`.
```
$ ifl check
tests: 1 of 1 pass
exploration: no violation in 21 states, 41 calls      [exit 0]
$ ifl release
released b324cfcb.py
```
Cause: `project.py:75` runs scenarios without evaluating invariants. The explorer misses it because integer arguments are only ever 1 and 2 unless samples are given (`ifl/world.py:466`), which is not documented.

### 1.4 `check` accepts a violated invariant inside its own bounds
`a3.py` §15
```
table T { m: {text: int} = {} }
operation make() { insert T {} }
operation mark(t: ref T, k: text) { t.m[k] = 1 }
invariant a_first: all t in T: len(t.m) < 2 or keys(t.m)[0] == "a"
explore.json: {"samples": {"k": ["a", "b"]}}

$ ifl check                                exploration: no violation in 16 states, 38 calls
$ ifl run  make, mark(T-1,b), mark(T-1,a)  step 3 ...: violated a_first
```
Maps that differ only in insertion order count as the same state, yet `keys` tells them apart. Cause: `ifl/values.py:108 Map`, used by `world.py:111 freeze` and `world.py:350`.

### 1.5 A promise (`keep`) that is untested or false is committed and released
`a4.py` §18, starting from `fn fee(a: int) -> int { return 1 }`
```
keep big(a: int) where a > 1000: fee(a) == old.fee(a)
replace fee: return if a > 1000 then 999 else 1

keep: big was NOT TESTED: no sampled input satisfies its `where`
committed revision 1bfddcfe    ... released 1bfddcfe.py
```
With `keep same(a: int): fee(a) == old.fee(a)` and a change above 100: "same holds on 42 inputs", committed and released. Integers are drawn from −1 to 40, and constants in the program are not tried.
SPEC 7: "Untested is reported and is not a pass". Cause: `project.py`, `laws`, fails only on `broken`.

### 1.6 A rule can be emptied without `--change-contracts`
`a5b.py` §22. `invariant fine: all t in T: valid(t.n)`. One batch makes `valid` return `true` and turns `+=` into `-=`: "committed revision 20661b3e", with only a "behaviour" line for `valid`.
Cause: `project.py:289` compares the text of rules only. `rollback` also removes an invariant without flag, check or message (`project.py:395`, `a6.py` §28).

## Medium: wrong refusals, wrong results, crashes

| # | Input | Output | Cause |
|---|---|---|---|
| 2.1 | `rename Status.closed shut` when a function takes a `Status`; `rename Money.amount units` when one takes a `Money` (`a4.py` §11d) | Refused: `'closed' is not Status`; `Money needs exactly the fields units, currency`. The guide promises that rename "updates every use" | `ifl/laws.py:191` gives old values to the new program |
| 2.2 | `enum State { open, paid(amount: int) }`, `flow state: open -> paid`, `b.state = paid(amount)` (`a2.py` §10) | `VIOLATED flow Bill.state Bill-1 went from open to (1,)`: this flow can never be taken | `world.py:171` |
| 2.3 | Request approved at the third vote (`a4.py` §17) | `Request-1 is stuck: ... no operation changes that any more`. False, and it blocks the commit. SPEC admits the look-ahead of two calls | `world.py:400` |
| 2.4 | False law with a variant that has a field: `law wrong(r: int): area(circle(r)) == r` (`a2.py` §5) | Traceback `KeyError: (139624913315136, '', 5)`, no counterexample | `project.py:432` |
| 2.5 | Law with `where a / b > 1` (`a2.py` §6) | Traceback `ZeroDivisionError`. **Through `ifl mcp` the server exits with 1 and answers nothing more** (`a5b.py` §24) | `laws.py:138`; `ifl/__main__.py:191` |
| 2.6 | Table defaults `one()`, `1 / 0`, `len(A)` (`a2.py` §7) | Pass the static check, then `NameError` / `ZeroDivisionError` / `NameError` | `check.py:873` |
| 2.7 | `run '[{"call":"make"}]'`; `call valid 5`; unknown bound in `explore.json`; test without `name` (`a5b.py` §23) | Tracebacks `KeyError`, `TypeError`, `TypeError`, `KeyError` | `__main__.py:141` |
| 2.8 | Local named `x²`; 100 branches of `else if` (`a2.py` §8, 9) | `SyntaxError` / `IndentationError` in generated code | `ifl/syntax.py:39`; `check.py:689` |
| 2.9 | `for x in (if a then xs else [7]) {` | Printed without brackets; the text does not parse, and `set` on that statement is refused with "expected an expression, found 'if'" | `syntax.py:450, 829` |
| 2.10 | `add-field Order where int = 0`; `add-value Status none`; `add-value Status 3` | Committed; the printed program no longer parses | `edit.py:307, 322` |
| 2.11 | `set f/s2 n => n; x += 5` (`a3.py` §13) | `no difference`, committed; the second statement is dropped silently | `edit.py:242` |
| 2.12 | `fill max 3` with `"limit ?max: "` in a string (`a3.py` §12) | The string becomes `"limit (3): "`, committed | `edit.py:263` |
| 2.13 | Swap `t.n = t.n * 2` and `t.n = t.n + 1` in an operation (`a4.py` §19) | The diff shows only `~ step`; `rect(w, h)` to `rect(h, w)` shows only `~ width` | `project.py:145` |
| 2.14 | `operation touch(t: ref T?)` (`a5b.py` §25) | `deps`: `fails with: none`; `call touch '{"t":"T-9"}'`: `fails not_found`. SPEC 4 calls these facts sound | not located |

## Low: contradictions of SPEC.md
- "Every call has a step budget": 16,000,000 `for` steps finish under a budget of 1,000,000 (`a8.py` §40).
- "Whole numbers of any size": Python's 4,300-digit limit ends the call (`a11.py` §54).
- "Only ids and layout are lost": comments on table fields and trailing comments are lost; `let a = n  # the base` moves its comment to the next statement (`a3.py` §14, `syntax.py:132`).
- Engines disagree: `let aﬁ = 1; let afi = 2; return aﬁ` gives 2 compiled, 1 interpreted (`a2.py` §8). Recursion of 200 calls works compiled and is "Exhausted" interpreted (`a5b.py` §21; known in selfhost/NOTES.md).
- A record field `__eq__` passes `check`; `==` then gives `TypeError` (`a11.py` §52). A refused `edit --dry-run` with `apply` still writes `history/library/` (`a10.py` §50).

# Part 2. Experiments

**2A. Numbers.** The published tables agree with `runs/results.jsonl`. One trap: the documented command `python3 analyse.py h1- h2- L1-` also matches the 20 pilot runs and prints a different table (90 smaller-tier
runs, 18 per arm: 18/18, 17/18, 18/18, 14/18, 15/18) from the one in maintenance/RESULTS.md (70 runs: 14/14, 13/14, 14/14, 10/14, 11/14).

**2B. The hidden judge accepts wrong programs** (`wrong.py`, one published correct program changed per task):

| Task | Error put in | Judge | In fact |
|---|---|---|---|
| tickets | `settle()` settles one booking per call | `correct=True` | the second booking stays `paying` |
| overbook | goods under way of *any* product block *every* product | `correct=True` | an unrelated order is not shipped |
| prices | `set_price` takes −1 | `correct=True` | the task wants `bad_price` |

Hidden rules say only what must not happen, `oracle.py:51` switches flows off, and exploration starts with one product. **I found no published verdict that this changes:** 17 stricter scenarios
over all 98 final programs, and a deeper search (two faults, two races) over 59 correct ones, overturned nothing.

**2C. What the failures measure.** Four of the seven smaller-tier IFL failures (all `tickets`) come from one facility that the IFL guide explains in half a sentence and the Python guide in a full one; RESULTS says so. A fifth,
`h2-ifl-edit-again`, left its work as a draft because an old test contradicted the task and the tool cannot edit tests. I judged that draft: `correct=True` (`draft.py`). RESULTS does not say that it was right.

**2D. README claims that the data do not carry**
1. "With a smaller model worse": the comparison fixed in advance is 1 against 4 pairs, p = 0.38. "21 of 28 against 41 of 42" pools arms afterwards, including `python-tests`, which has other tools.
2. "21 of 24 times unasked": every agent's guide already told it to leave open points open and say so.
3. "As cheap as Python": true only against Python with an invited library. Against Python without one, IFL with a library costs 12% more (larger tier: 10,364 / 9,293) and 26% to 44% more (smaller tier: 34,857 and 39,843 / 27,728). Three groups per cell.
4. "Four experiments" does not mention `experiments/tournament/PROTOCOL.md`, a protocol without results.
5. `machine/` is listed but was not in the tree I was given.

# Part 3. Novelty and usefulness

`docs/LANDSCAPE.md` is candid ("Nothing on this language's feature list is new"), and README's main answer is "no". What is left to attack:
1. The one combination "not found" elsewhere is a gate in which everything "must all hold". By 1.1 to 1.6 it does not yet do that.
2. "Facts ... that are always right" is the advantage claimed over the Python library. 2.14 shows a wrong fact, 1.1 wrong conclusions from facts.
3. Missing neighbours: [Stateright](https://docs.rs/crate/stateright/latest) (model-checks executable Rust actors over lossy networks and runs the same code) and
   [Coccinelle](https://kernel.org/doc/html/v6.10/dev-tools/coccinelle.html) (reusable program changes kept in the Linux kernel; compare idioms). From search summaries only; I ran neither.
4. No experiment has an agent that tries to get around the rules, so that supposed benefit of a language is untested.

# Examined and found sound
- The project's 339 tests pass; `demo.py`, both allocation scripts and step 3 of EVALUATE.md do what is described.
- 2,502 random well-typed programs in the last fuzz run: both engines and print/parse agree, except for 2.9 (172 programs).
- 614 random edits, slice against full check: no miss except 1.1(b), found in both programs tried. Deleted writes are handled correctly.
- Edits reported as invalid changed nothing in the cases I tried, apart from the dry-run files above.
- Checksums of tasks and judge; 212 runs and 228 tasks; 11 outside-directory commands in 6 runs; starting states do not switch exploration off (82 programs).

# Suspected, not verified
- A batch that renames something added in the same batch may be refused as "alters invariant".
- An error or hole inside the two-call look-ahead probably hides a stuck row (`world.py:452`).
- The payments example's `reconcile` marks a charge as failed if the charge lands late. The project says this order of events is not modelled; I read it and did not run it.

# Not reached
- Whether protocols were committed before the runs (git history was outside my directory); transcripts (not published).
- Judging again with the present version: stopped after 88 of 150 programs. I compared the first 48 with the published verdicts (no difference), not the other 40 (not published). Not tried with the experiment's version, 5dd2e91.
- `arena/rivals`, the self-hosted interpreter, `edit --ask`, `--since`, `requirements.ifl`, most of the idiom machinery, existing citations in LANDSCAPE.md.

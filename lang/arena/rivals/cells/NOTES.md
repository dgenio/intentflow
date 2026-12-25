# Notes on cells

**The idea.** A program is a set of one-line cells with stable addresses; there are no blocks and no meaningful line order. Each cell carries its own place, loop and guard, so it can be read, replaced or deleted alone. An edit is therefore a list of whole cells to put and addresses to delete.

## Notations tried on the base program

Tokens by two public tokenizers (`o200k_base` / `cl100k_base`), only a proxy for others.

| notation | lines | tokens |
|---|---|---|
| nested text (`program.ifl`) | 172 | 1331 / 1331 |
| A: strict three-address code, one operation per cell | 210 | 2551 / 2535 |
| **B: guarded cells that hold whole expressions (chosen)** | 82 | 1348 / 1355 |
| C: B written as logic facts, `cell(op, 10, "guard", "action")` | 82 | 1766 / 1777 |
| D: B with bare numbers under a header line | 82 | 1245 / 1249 |

- A shows that flatness taken to its end is a loss: the names of intermediate values cost more than the brackets they replace.
- D is 8% cheaper than B, but its lines mean nothing alone and differ from what an edit must say. I kept B.
- **Flat code is not shorter than nested code.** Addresses and repeated guards cost what brackets and indentation cost.

Six typical edits on this program, tokens to write: cells 168, the statement-graph edits of `ifl` 196, replacing text (old and new) 266. Guarding existing statements and inserting gain most; a small change in a long line costs more (13 against 7), because the cell is the unit. I chose and wrote these edits myself, and the gain is tens of tokens in tasks that cost thousands.

## Easy

Checks in sequence, effects and their outcomes, one-line loops, all of the base program. `uses NAME` and `context NAME` are only filters over lines, yet give readable slices. Guarding an effect needs one changed cell, because the outcome of a skipped effect is none and every `if paid == ok:` is then false.

## Hard, and what I did

- **"Else".** Blocks test a condition once; flat code tests it again in every cell. A cell can change what the next guard asks, so that both halves run. The checker rejects this when guards read the same field or var and something in between may change it. It is conservative: clamping a var with two guards needs an extra cell.
- **Skipped definitions.** A name is none where its cell was skipped, and its type says so. Random programs (about 5,000 accepted, 60,000 runs) never used a missing value; removing the rule made the same test fail at once.
- **Repeated guards** cost about 3 tokens per cell when named. Three or more conditions in depth read badly.
- **Loops** still need neighbouring cells (`each x:`), so order and adjacency are not fully gone.
- **Addresses** never shift, and there is always room between two. But after many edits they carry no meaning beyond order, and a wrong number silently replaces a cell; the tool answers with the old text.

## Not expressible

Taking apart enum variants with fields, contracts on fns, closures, ops that only other ops may call. In `inventory/`, the internal operation `finish` is therefore written out in both `ship` and `settle`: one status change and one loop each. Long pure expressions stay nested inside a cell; I consider that right, given A.

## Expectations

Better than ordinary code: small insertions, deletions and guards in long operations; forgotten lost replies; finding everything that touches a field. Worse: writing a new operation (no gain), deep conditions, algorithms with nested loops. In my own trial the first version of all three operations I added was refused, for a reserved word, a parameter named like an enum variant, and a guard rule that I then relaxed; each passed on the second try. That is one author's trial, not a measurement of agents.

## What would falsify it

Agents make as many or more logic errors in flat operations than in nested ones on the same tasks; or total task tokens, guide included, do not fall. The second is likely on programs of this size. The gain, if any, should appear in long operations and many successive edits, so test there.

## Size

About 900 lines (770 without blanks and comments), not 600; about 120 of them check the two dangers above, which nested code does not have. It subclasses `ifl.check.Compiler` for expressions, so changes there can break it; `test_cells.py` shows it.

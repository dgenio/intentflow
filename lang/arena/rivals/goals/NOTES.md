# Notes on goals

**The idea.** A program is only what must be true: the schema, the rules, and for each operation its refusals, its effects and its outcomes. A deterministic search picks, for every point in every operation, the first option in a fixed order that the tests and the explorer do not refute. The result is recorded with a digest of the specification and is never edited: a change request changes the specification.

**How the search works.** Each operation becomes a plan with open slots ("`payment.status` before `charge`"), each with a short list of options read off the outcomes, the enum and the effects. A failing run rules out every program that agrees on the slots that run looked at, and options that give the same value in that run fall together. The payments program has 24 open slots and about 10^22 combinations; 41 were tried. The idea is not new: VerC3, Scythe and PSKETCH complete protocols and concurrent sketches from counterexamples. What is tried here is using it as the only way to write ordinary operations.

**Found, not written.** Recording `capturing` before the charge, also without the `flow` line, from the overlapping run that charges twice. Returning the existing payment for a repeated order. Settling by asking whether the effect took place. In `inventory`, `if order.status == shipping` after the answer, because `settle` may have run in between.

**Easy to express.** Refusals, state changes, upserts, changes to many rows, totals, reactions to lost answers. Both ports are a little shorter than the statement versions, but only by 7 to 12 per cent, so size is not an argument for this.

**Hard.** Changing something that no outcome mentions needs `change`. `before(...)` is easy to forget. Relative changes (`stock == before(stock) - qty`) are harder to satisfy than absolute ones (`stock == bought - shipped_out(p)`).

**Cannot be expressed.** Effects in a loop, effects after an outcome other than `ok`, the same effect twice in one operation, operations that call each other, deleting rows. Functions are definitions and not searched for: an algorithm has to be written out as one expression, so this is a language for stateful services, not for general computation. Options are single expressions; a solution that needs two cooperating new conditions in one place is not found.

**What an agent should do better.** Interleavings, lost answers and crashes, where ordinary code is usually wrong and the reason is hard to see. Changes that would silently break a rule: they are refused with the shortest run that shows it.

**What an agent will do worse.** Anything whose mistake is in the specification. A wrong `refuse` or a wrong `fn` is a wrong program here as anywhere else, and most business logic is refusals and functions, which are written by hand. Bugs move from the steps to the rules; they do not disappear. A missing rule gives a program that satisfies everything and is still wrong: `refund_all` without an amount refunds the right sum and stores another one. The tool lists such guesses, but somebody has to read the list. A conflict between clauses can also be harder to act on than a failing line of code.

**Costs.** Every change is a search and an exploration: 3 to 15 seconds for most changes to these programs, about 45 with two effects in a row, most of it exploration that any architecture here would pay. All operations are searched together, because one operation's choice can break another. Both programs joined into one with 17 operations took 63 tries and 9 seconds at depth 3, 6 of them for the final exploration; so far exploration is the limit and not the search, but nothing here shows that this holds for fifty operations. When the time runs out there is no program at all. The guarantee is bounded: what a deeper run would refute is accepted, and "also possible" is judged one step shallower still.

**The code is too big.** About 1,700 lines, 1,350 without comments and blank lines, against a target of 600. Half is the search with its explanations. That is a cost of the idea: when nobody writes the steps, the tool has to explain them.

**A warning for experiments.** `tests.json` steers the search. Hidden tests copied into the project directory before `load` would be used to write the program. Load first, then run the hidden tests against the loaded `App` from another directory.

**What would falsify the idea.** (1) Agents given the same change requests get no fewer interleaving bugs past hidden tests than with statements. (2) They spend more tokens repairing conflicts than they save on steps. (3) Most real requests need an operation from the "cannot" list. (4) Search time grows faster than exploration as operations are added. (5) Reviewers accept surprising programs because the tool said that all is well. The first two are the ones to measure, and I expect (3) to hurt most.

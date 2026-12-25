# Which way of writing programs is easiest to learn? Plan

**State: stopped during calibration. No counted run exists, so there is no result.** See [Calibration so far](#calibration-so-far).

Written before any counted run. Results go to `RESULTS.md`, whatever they are.

## Question

The other experiments use large models that have read a million Python programs. A new notation starts behind there, and we cannot tell
whether it is bad or only unknown. Here every model starts from nothing. The same small transformer learns the same programs from the same
tables. Only the way the programs are written differs. Which notation gives the most correct programs for functions never seen before?

## Set-up

- **World.** Values from 0 to 7, two inputs, eleven total operations (`add sub mul and or xor shl shr lt eq sel`), constants 1, 2, 3 and 4,
  one to four operations, results may be used twice. A function is its table of 64 results, so "correct" is decided completely.
- **Task.** The model sees the whole table of a function, all 64 results, and writes a program that computes it. (A first version showed 16 random
  examples. In calibration it solved 4 of 1,000 functions, so it could not have told notations apart.)
- **Split by meaning.** A tenth of all functions, chosen by a hash of their table, never appears in training in any form. The 1,000 test
  functions come from there, each once.
- **Learner.** Transformer, 3 layers, width 64, about 150,000 parameters, batches of 64, 4,000 steps, 60,000 training programs. Everything that can be
  equal is equal: programs, their order, first weights of the shared parts, optimiser.

| | Conditions | What stays fixed |
|---|---|---|
| A, meaning | `tree` (operation before its arguments), `stack` (after them), `register` (named places, reused), `flow` (instructions that name the instructions they read) | one token for each operation, place and constant |
| B, encoding | `flow`; `near` (the same with distances instead of numbers); `bits` (the same as zeros and ones, four for each field); `whole` (one token for each different instruction) | the instructions and their order |
| C, compounds | A world with habits: 60% of steps come from eight fixed fragments, such as `min`. In `tree` form: `habits-base`; `habits-found` (eight fragments found by compression in the training programs); `habits-random` (eight fragments from random places); `habits-planted` (the true eight, the best that finding could do) | the programs |

Five seeds for each of the eleven conditions, 55 runs. Seeds 1 to 5. Seed 900 was used to choose the size of the model and the number of steps, with
`tree` and `flow` only.

## Measures

**Primary:** share of the 1,000 test functions for which the likeliest program is right on all 64 inputs.

Secondary: *searched*, whether one of 16 draws is right (the table is known, so a wrong draw can always be recognised); share that is a program at all; all of it by the size of the hidden program; tokens for each program; seconds.

Comparisons, each paired by seed, with the difference in points and its range over the five seeds: `stack`, `register` and `flow` against `tree`; `near`,
`bits` and `whole` against `flow`; `habits-found` against `habits-base` and against `habits-random`. We call something a difference only if all five seeds agree in
direction (chance 1 in 16 for one comparison without a real difference; there are eight, so expect half a false one).

## Expected

`tree` best, because the decision at the top comes first and nothing has to be named. `register` worst of A, because places are arbitrary. `bits` below
`flow`; `whole` below `flow` as well, because it cannot see that two instructions share an operation. Found compounds help here, because the world was made to have
habits, and random ones help less. If found compounds do not help even here, they will not help anywhere.

## What it cannot show

A tiny model, a tiny world, programs without loops, memory or effects. Large models tokenise text and know other languages. A result here is a
reason to test something with them, not an answer about them. Equal steps are not equal cost: `bits` is four times as long, and we report the seconds.

## Calibration so far

All with seed 900 and 4,000 steps, for `tree` and `flow`. The aim is a set-up in which 20 to 70% of the test functions are solved, because then notations can differ.

| Set-up | `tree`, right of 1,000 | `flow`, right of 1,000 |
|---|---|---|
| 4-bit values, up to 6 operations, 16 examples shown | stopped at 3,000 steps | 4 |
| 4-bit values, up to 6 operations, whole table shown | 37 | 19 |
| 3-bit values, up to 4 operations, whole table shown (what the code does now) | stopped early, loss 1.35 after 1,000 steps | stopped early, loss 1.12 after 2,000 steps |

One seed says nothing about which notation is better. Next: finish the third row (about ten minutes on two processors), and if it is still under 20%, train longer or raise the width before
starting `run_all.py`.

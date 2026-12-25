# Plan for step 3, written before the runs

Fixed on 2026-12-25, before any run with the seeds below. Changes after this point are listed at the end.

## Question

If programs are produced by blind change and selection, which representation of the same operations gives the most
working programs per evaluation? And do compounds found on other programs help, or does any set of extra
instructions do the same?

## What was tried before this plan

Seeds 900 to 902 were used to set the budget, to drop two of the twelve tasks (two that nothing had solved; two others
that nothing had solved stay in), and to fix an unfair stack: when all operations were equally likely, random stack
programs ran out of values and the plain stack search solved 0 of 60 runs. Half of the new stack instructions now push
a value. A repair search that walks away from the
broken program solved 2 of 42 calibration runs, so the repair search now stays where it is.
None of these runs is counted.

## Experiment A: search (primary)

- Representations: stack, register, flow (dataflow graph), tree (expression). Same 13 operations, same random
  immediates, at most 32 instructions, nodes or tree nodes, four extra slots for stack and register.
- Variants: `base`; `found`, eight compounds without control or memory found on the five discovery families;
  `random`, eight joins drawn at random from the same programs, a new draw for each seed; `total`, base operations
  under semantics without traps (skip an operation that lacks values, division by zero gives 0, missing result is 0).
- Search: a random program of 1 to 8 instructions that runs; then one parent and one child at a time; the child stays
  if its error is not larger. One change with chance 1/2, two with 1/4, and so on. No crossover, no restarts.
- Error: bits of difference, summed over 16 inputs drawn from the seed.
- Budget: 8,000 evaluations per run, drawing the start included. 10 tasks, seeds 0 to 39, so 6,400 runs.
- **Solved** means: right on 200 inputs that the search never saw.

Primary comparisons, two-sided Mantel-Haenszel tests stratified by task (and by representation in 4), Holm over the
five, level 0.05:

1. flow against stack, base
2. flow against register, base
3. tree against flow, base
4. found against random compounds, all four representations
5. total against strict semantics on the stack

Each is reported with the difference in success rate and a 95% interval that draws tasks and then seeds. With ten
tasks that interval says how far the result depends on the tasks; a test that passes while the interval includes zero
will be reported as "holds for these tasks only".

Expected: tree > flow > register > stack; found barely better than random; total better than strict.

## Experiment B: single changes to real programs (descriptive)

The 36 programs, 200 changes for each of: one change, two changes, one flipped bit in the byte form, one in the packed
form. Tables of 16 compounds from the discovery families. Each result is refused, trap, over ten times the steps,
same outcome on six inputs, or changed. Reported: shares, and the number of different new behaviours in 200 changes.
Intervals draw programs. No tests.

## Experiment C: repair (secondary)

Five times per program, one operator, variable or number in the source is replaced by another so that the program
fails at least one of eight cases. The broken source is compiled to each representation. Single changes to it are
drawn, up to 5,000, until all eight cases pass. Solved means: also right on 32 other cases. Reported: share solved and
evaluations used. Tests as above, stratified by program, Holm over three: register against stack, flow against
register, tree against register; all base.

## Rules

Every run is kept in `results/`. A crash is a bug to fix, and then the whole experiment is run again. Evaluations are
the budget; operations executed and seconds are reported next to it and not mixed with it.

## Changes after the runs started

Experiment C stopped in some parts: an inserted fault can make a condition constant, and the translation to a graph
refused that. The translation now resolves constant conditions, and faults that still have no graph (a loop that never
ends, a constant division by zero) are drawn again. As the rules say, the whole of C was run again; the parts that had
finished were not looked at.

Three additions, all exploratory and marked as such in RESULTS.md:

- `sample`: the budget of experiment A spent on independent random programs, base operations, same seeds. A search
  that does not beat this says nothing about evolvability. Added after experiment A had finished.
- The comparisons of `found` and `random` with `base`, and of register with stack.
- For experiment C, a count of how many opcodes and operands of the compiled program one fault in the source changes.

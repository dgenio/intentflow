# What the machine level showed

Three small machines (stack, register, dataflow graph) run the same 64-bit integer operations on the same 36 programs.
Every number comes from `results/`. Prior work on almost every part is in
[MACHINE-LANDSCAPE.md](../docs/MACHINE-LANDSCAPE.md); nothing here is claimed to be new. Intervals are 95%.

```
cd lang
python -m machine.reproduce                   # recomputes a share, checks it against results/, prints every table: 30 s
python -m pytest -q machine/test_machine.py   # 26 tests, 20 s
```

## Tables

### 1. The same 36 programs in each form

Each column measures something else, and they do not rank the forms the same way.

| | source text | stack | register | flow |
|---|---|---|---|---|
| stored bytes, byte form | - | 2,807 | 2,424 | 4,109 |
| stored bytes, fewest whole bits | - | 1,604 | 1,414 | 3,106 |
| stored bytes, arithmetic coding, no model sent | - | 1,349 | 1,534 | 3,082 |
| stored bytes, arithmetic coding, model from the other families | - | 1,019 | 1,043 | 1,757 |
| tokens of the text (public vocabulary of 200,000) | 2,449 | 5,368 | 4,574 | 12,006 |
| tokens of the byte form written as hexadecimal | - | 2,038 | 2,066 | 3,896 |
| prediction steps, one per opcode and operand | - | 2,678 | 2,281 | 3,930 |
| instructions | - | 1,684 | 785 | 1,250 |
| operations executed, 16 held-out programs | - | 112,304 | 49,890 | 102,509 |
| of these arithmetic or memory | - | 31,705 | 31,705 | 32,469 |
| operand traffic (stack cells, slots, arcs) | - | 211,759 | 86,923 | 357,256 |
| data memory accesses | - | 5,006 | 5,006 | 5,006 |
| time per run, Python interpreter | - | 143 µs | 69 µs | 1,750 µs |
| time per run, interpreter written in wasm | - | 1.52 µs | 0.95 µs | not built |
| time compared with that interpreter, compiled to wasm | - | 0.19 | 0.29 | not built |
| correct results | all | all | all | all |

The graph does 4.5 operations per round if there is unlimited hardware, with up to 233 values waiting at once.

### 2. Sixteen compounds found on other programs

Sizes: each program is measured with a table found on the eight other families. Execution and time: tables from five
families (bits, money, numbers, search, text), 16 programs from the other four (folds, sorting, dynamic programming,
grids). Relative to the base operations.

| machine | compounds | bytes, byte form | bytes, packed | prediction steps | dispatches | time, Python | time, wasm interpreter | time to decode |
|---|---|---|---|---|---|---|---|---|
| stack | found | 0.73 [0.71, 0.75] | 0.84 | 0.66 | 0.64 [0.52, 0.69] | 0.62 | 0.72 [0.67, 0.78] | 0.61 |
| stack | random | 0.98 [0.97, 1.00] | 1.13 | 0.92 | 0.93 [0.92, 0.94] | 0.93 to 0.98 | 0.93 to 1.08 | 0.91 to 0.96 |
| register | found | 0.86 [0.84, 0.89] | 0.96 | 0.79 | 0.78 [0.70, 0.82] | 0.84 | 0.96 [0.93, 0.99] | 0.77 |
| register | random | 1.01 [1.00, 1.03] | 1.12 | 0.95 | 0.95 [0.94, 0.95] | 0.92 to 0.98 | 0.96 to 1.01 | 0.92 to 0.98 |
| flow | found | 1.00 [0.99, 1.02] | 1.01 | 0.97 | 0.95 [0.95, 0.97] | 0.97 | not built | 0.98 |
| flow | random | 1.01 [1.00, 1.03] | 1.08 | 0.98 | 0.98 [0.97, 0.99] | 0.98 to 0.99 | not built | 0.98 to 0.99 |

The table costs 87, 118 and 66 bytes. In packed form it pays for itself after 13 programs (stack), after 69 (register)
and never (flow).

### 3. Search for ten small functions (planned, primary)

6,400 runs, 40 per task and arm, 8,000 evaluations each. Share of runs that are right on 200 hidden inputs.

| | base | compounds found | random compounds | no traps | random programs instead of search | evaluations per run, base | operations per evaluation, base |
|---|---|---|---|---|---|---|---|
| stack | 0.155 [0.04, 0.29] | 0.120 | 0.087 | 0.188 | 0.003 | 7,107 | 18 |
| register | 0.150 [0.03, 0.30] | 0.133 | 0.138 | 0.175 | 0.005 | 6,831 | 17 |
| flow | 0.225 [0.06, 0.43] | 0.245 | 0.220 | 0.250 | 0.000 | 5,838 | 16 |
| tree | 0.367 [0.18, 0.57] | 0.378 | 0.323 | 0.390 | 0.168 | 4,021 | 14 |

| planned comparison | difference | p, Holm | |
|---|---|---|---|
| flow - stack | 0.070 [-0.010, 0.165] | 0.005 | holds for these ten tasks only |
| flow - register | 0.075 [0.010, 0.152] | 0.002 | holds |
| tree - flow | 0.143 [0.055, 0.240] | 4e-08 | holds |
| found - random compounds | 0.027 [-0.002, 0.058] | 0.035 | holds for these ten tasks only |
| stack without traps - stack | 0.033 [-0.010, 0.087] | 0.17 | no difference shown |
| *not planned:* found - base | -0.006 [-0.033, 0.021] | 1 | no difference shown |
| *not planned:* register - stack | -0.005 [-0.085, 0.070] | 1 | no difference shown |

### 4. One change to a real program, and repair

Shares of 200 changes to each of 36 programs, then the search for one change that repairs a fault put into the source
(180 faults, at most 5,000 evaluations, right on 32 hidden inputs).

| | refused | trap or too long | same outcome | changed | new behaviours in 200 | faults repaired | median evaluations |
|---|---|---|---|---|---|---|---|
| stack | 0.07 | 0.53 | 0.12 [0.11, 0.13] | 0.29 [0.27, 0.31] | 23 [20, 26] | 0.76 [0.66, 0.84] | 919 |
| register | 0.12 | 0.22 | 0.20 [0.19, 0.22] | 0.46 [0.44, 0.48] | 34 [30, 38] | 0.86 [0.77, 0.93] | 632 |
| flow | 0 | 0.43 | 0.20 [0.18, 0.21] | 0.38 [0.34, 0.43] | 32 [27, 36] | 0.55 [0.45, 0.64] | 3,156 |
| tree | 0 | 0.26 | 0.15 [0.13, 0.17] | 0.59 [0.57, 0.62] | 43 [38, 48] | 0.91 [0.84, 0.96] | 466 |
| stack, one bit, byte form | 0.62 | 0.19 | 0.02 | 0.17 | 19 | | |
| stack, one bit, packed | 0.58 | 0.17 | 0.04 | 0.21 | 20 | | |
| register, one bit, byte form | 0.65 | 0.08 | 0.02 | 0.25 | 25 | | |
| register, one bit, packed | 0.48 | 0.12 | 0.05 | 0.35 | 29 | | |
| flow, one bit, byte form | 0.39 | 0.25 | 0.11 | 0.25 | 26 | | |
| flow, one bit, packed | 0.33 | 0.30 | 0.11 | 0.26 | 24 | | |

Repair, planned tests: register - stack 0.10 [0.02, 0.18], p 0.026; flow - register -0.31 [-0.41, -0.21], p 3e-10;
tree - register 0.05 [-0.01, 0.12], p 0.15.

### 5. The pilot

The published numbers come out exactly: 479, 225, 188, 204 and 560, 240, 328, 208 bytes. Below, 200 other seeds, bytes
for 40 programs with the table included (all intervals within 1.2%).

| coder | table | training family | shifted family |
|---|---|---|---|
| packed operations | 0 | 226 | 240 |
| learned pairs | 8 | 187 | 322 |
| the same, with the shortest parse | 8 | 187 | 322 |
| learned pairs or packed, one spare bit in the count says which | 8 | 187 | 248 |
| pairs chosen after seeing both families | 8 | 203 | 208 |
| pairs chosen blind, from random valid programs | 8 | 235 | 263 |
| arithmetic coding, order 0 | 7 | 220 | 252 |
| arithmetic coding, order 1 | 63 | 209 | 413 |
| deflate with all training programs as dictionary | 1,330 | 1,599 | 1,801 |
| entropy of the generator | 0 | 78 | 60 |

## What they mean

**The pilot.** Two of its conclusions survive. Learned pairs beat packed operations on their own family for 200 of 200
seeds, and they pay for their table after 7 programs; 5 training programs give 84% of the saving that 120 give. Two do not survive. The loss on
the shifted family is not caused by learning: 80 of its bytes come from the wider opcode field and 8 from the table,
and one spare bit removes nearly all of it. The fixed table was not robust because it was fixed but because it had seen
the answer: a blind one is worse than no table on both families. Order-1 arithmetic coding makes smaller programs than
the pairs (146 against 179 bytes without tables), but its model is larger and it suffers most from the shift.

**Real programs do not show the pilot's penalty.** Compounds found on five families shrink the other four as much as
their own (packed stack code: 0.80 of base held out, 0.86 at home). Eight compounds are the best number for total size
on the stack, because the stack machine has 24 opcodes and eight more fit in the same five bits.

**Entropy coding wins on bytes and on nothing else.** Adaptive arithmetic coding without any table equals 16 stack compounds
with their table left out (1,349 and 1,348 bytes); with a model it is far ahead. It saves no prediction step, dispatch or
fetch. Compounds do, and on the stack they cut the time of a real interpreter by 28%. On the register machine 22% fewer
dispatches save 4%, while Python's slow dispatch makes it look like 16%. Compiling saves 71 to 81% of the time without
any compound.

**The machines differ only in transport.** Arithmetic and memory accesses are the same. The stack spends 72% of its operations on
moving values and on control, the graph 68%, the register machine 36%.

**Fewer bytes are not fewer tokens.** Assembly text costs a language model 1.9 to 4.9 times the tokens of the source. Written as
hexadecimal, the stack code costs fewer than the source. Whether a model gets such bytes right was not tested.

**Validity is not evolvability.** Removing every trap from the stack machine gave no clear gain. One change leaves a graph valid
in every case for the decoder, and the graph is still the worst to repair. Trees come first in both
experiments, though in repair not clearly ahead of registers. The graph's lead in finding new functions turns into a large deficit when a real program must
be repaired. One reason: a single fault in the source is a single wrong field in 178 of 180 register programs, but only
in 112 stack programs and at least 101 graphs.

**Part of the tree's lead is not search.** Random trees alone solve 17%. What search adds is 0.15 (stack), 0.15 (register), 0.23
(flow) and 0.20 (tree).

**Compounds did not help the search.** They beat random compounds slightly and base operations not at all. Random ones may even
harm. This is the clearest negative result.

**The predicted order was wrong.** The plan expected tree, flow, register, stack. Stack and register came out equal in
search. The share of changes that give a new behaviour does not predict the order either: register leads flow there.

**A fair stack was needed.** With all operations equally likely the stack solved 0 of 60 calibration runs, because random
code ran out of values. With half of the new instructions pushing a value it caught up with registers. The mix of operations
offered to the search mattered more than the choice between these two machines.

## Semantics, encodings, versions

- Precise semantics are at the top of `core.py`: wrapping, rounding division, traps, and a limit that counts base operations,
  so it does not depend on the table. All machines step, inspect, replay and stop at the limit.
- `alt.py` is a second decoder and evaluator that shares no code with the first. They agree on 4,500 random programs in
  two encodings, on all compiled programs, and with Python running the source itself. wasm agrees too, also on the edges
  of the number range. While writing it, this comparison exposed one rule of the graph machine that was not well defined.
- Encodings know only the signature of a machine, so machine and encoding vary independently.
- A compound is an exact list of base operations. A table is named by the hash of its content. A receiver without the
  table refuses the program, and the sender then writes the base operations (`encode_for`). A receiver alone cannot
  recover: it would need the table.
- Translations: stack to register, register to stack, register to graph, and graph to register only without loops.

## Limits

- 36 small programs by one author, one simple compiler. It writes `eq(eq(x, 0), 0)` for `x != 0`, and some compounds only repair that.
- Search tasks have one to three inputs and no loops; five of the ten were solved at most once by
  every form but trees, and one by none.
  Success differs so much between tasks that the intervals over tasks are wide. No crossover, no restarts, one setting.
- Mutation operators are natural for each form but not identical. Faults were made in the source tree, which favours trees.
- Flow compounds have one output and no state, which leaves out most of what a graph repeats. Memory accesses in graphs are fully
  ordered, so more parallelism may be possible.
- The wasm versions have no step limit. Times are the fastest of nine rounds on a shared machine with load above 10.
- Model costs for arithmetic coding are estimated at one byte per context. Energy was not measured. No language model or trained
  network wrote anything here.
- Three analyses were added after the plan and are marked; see the end of [PLAN.md](PLAN.md).

## Files

`core.py` machines; `alt.py` second implementation; `codec.py` encodings; `compounds.py` tables; `translate.py`, `ir.py`,
`programs.py` source and compilers; `wasm.py` the established target (optional: `pip install wasmtime`); `evolve.py` changes and
search; `exp_code.py`, `exp_evolve.py`, `pilot.py` experiments; `stats.py` intervals and tests.

Full runs: `exp_code sizes | execution | clocks | sweep`, each under two minutes; `exp_evolve search | sample | landscape | repair PART PARTS`,
about three processor hours in total. Token counts in `results/tokens.json` were made once with an outside tokenizer.

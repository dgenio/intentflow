# Where the work stands

For whoever continues, person or agent, without having seen how it got here. As of 2026-12-25. What to do next is in [BACKLOG.md](BACKLOG.md).

**Finished:** the language, its opponents, five experiments with agents, the experiments below the language (`machine/`), and a first [independent review](docs/review/REPORT.md). See
[README.md](README.md). `python3 -m pytest -q tests arena machine` passes.

**Not finished:**

| Part | State | Next command, from `lang/` |
|---|---|---|
| Defects from the review | open, [#183](https://github.com/dgenio/intentflow/issues/183) to [#192](https://github.com/dgenio/intentflow/issues/192) | `cd docs/review && python3 a1.py` shows the first |
| `experiments/checks`, [#194](https://github.com/dgenio/intentflow/issues/194) | protocol, programs and tools are ready; no agent has run | `C_WORK=/somewhere python3 experiments/checks/evolve.py sets` |
| `experiments/small-models`, [#195](https://github.com/dgenio/intentflow/issues/195) | stopped during calibration; no counted run | `python3 experiments/small-models/learn.py tree 900 4000` (needs jax and numpy) |

**Commit ids in protocols and results** belong to the original commits of pull request #182. Merging rewrote them. `git fetch origin pull/182/head` brings them back, to check that each protocol came before its runs.

**Do not** tune the language or the checks on the unseen sets of `experiments/checks`, and do not change a protocol after its first run without saying so in it.

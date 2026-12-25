# Where the work stands

For whoever continues, person or agent, without having seen how it got here. As of 2026-12-25.

**Finished:** the language, its opponents, and five experiments with agents. See [README.md](README.md). At this commit `python3 -m pytest -q tests arena/rivals` gives
490 passed, and `python3 -m pytest -q machine` 26 passed (Python 3.13).

**Unfinished:**

| Part | State | Next command, from `lang/` |
|---|---|---|
| `experiments/stuck` | 157 of 218 programs scanned | `python3 experiments/stuck/scan.py 2`, then `python3 experiments/stuck/report.py` and bring RESULTS.md up to date |
| `experiments/checks` | protocol fixed, no agent has run. `planted-1.jsonl` should reach 60 programs and `planted-2.jsonl` 40 | `python3 experiments/checks/corpus.py planted 1 60 inventory` and `… planted 2 40 other`, then `C_WORK=/somewhere python3 experiments/checks/evolve.py sets` |
| `experiments/small-models` | size of the task is still being calibrated with seed 900; no counted run | settle PLAN.md, then `python3 experiments/small-models/run_all.py 4000` (needs jax and numpy) |
| `machine` | search and landscape are done; the repair part is running; RESULTS.md is not written; not reviewed | `python3 -m machine.exp_evolve repair 0 12`, up to `11 12` |
| Review from outside | a first adversarial review of the semantics and the experiments is running | fix what it finds, before anything here is called stable |

**Do not** tune the language or the checks on the unseen sets of `experiments/checks`, and do not change a protocol after its first run without saying so in it.

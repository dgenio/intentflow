"""python analyse.py: the tables of RESULTS.md from results.jsonl."""

import json
from collections import defaultdict
from pathlib import Path

PAIRS = [("stack", "tree"), ("register", "tree"), ("flow", "tree"), ("near", "flow"), ("bits", "flow"), ("whole", "flow"),
         ("habits-found", "habits-base"), ("habits-found", "habits-random")]  # fmt: skip
ALSO = [("habits-planted", "habits-base"), ("habits-planted", "habits-found"), ("habits-random", "habits-base")]

runs = defaultdict(dict)
for line in (Path(__file__).parent / "results.jsonl").read_text().splitlines():
    r = json.loads(line)
    runs[r["condition"]][r["seed"]] = r


def share(r, key):
    return 100 * r[key] / r["of"]


def mean(values):
    values = list(values)
    return sum(values) / len(values)


print("| Notation | right | range | right in 16 draws | is a program | tokens | words | minutes |\n|---|---|---|---|---|---|---|---|")
for name in dict.fromkeys([*("tree", "stack", "register", "flow", "near", "bits", "whole"), *runs]):
    rs = list(runs[name].values())
    if rs:
        right = [share(r, "right") for r in rs]
        print(f"| `{name}` | {mean(right):.1f}% | {min(right):.1f} to {max(right):.1f} | {mean(share(r, 'searched') for r in rs):.1f}% | {mean(share(r, 'programs') for r in rs):.1f}% "
              f"| {mean(r['tokens'] for r in rs):.1f} | {mean(r['words'] for r in rs):.0f} | {mean(sum(r['seconds']) for r in rs) / 60:.0f} |")  # fmt: skip

for title, pairs in (("Planned", PAIRS), ("Not planned", ALSO)):
    print(f"\n{title} comparisons, points\n\n| | right | each seed | all agree | in 16 draws | each seed |\n|---|---|---|---|---|---|")
    for a, b in pairs:
        seeds = sorted(runs[a].keys() & runs[b].keys())
        if not seeds:
            continue
        cells = []
        for key in ("right", "searched"):
            d = [share(runs[a][s], key) - share(runs[b][s], key) for s in seeds]
            cells += [f"{mean(d):+.1f}", " ".join(f"{x:+.1f}" for x in d)] + ([("yes" if all(x > 0 for x in d) or all(x < 0 for x in d) else "no")] if key == "right" else [])
        print(f"| `{a}` − `{b}` | " + " | ".join(cells) + " |")

print("\nRight by operations in the hidden program\n\n| Notation | " + " | ".join(map(str, range(1, 7))) + " |\n|" + "---|" * 7)
for name, rs in runs.items():
    by = [[sum(r["right_by_size"][str(n)][i] for r in rs.values()) for i in (0, 1)] for n in range(1, 7)]
    print(f"| `{name}` | " + " | ".join(f"{100 * a / b:.0f}%" if b else "" for a, b in by) + " |")

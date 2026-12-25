"""Tables for RESULTS.md from the raw data in `runs/results.jsonl`. Usage: python3 analyse.py [run prefix ...]"""

from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from math import comb
from pathlib import Path

DATA = Path(__file__).parent / "runs" / "results.jsonl"
PAIRS = [
    ("rules and explorer", "python-text", "python-tests"),
    ("structured edits, Python", "python-edit", "python-text"),
    ("structured edits, IFL", "ifl-edit", "ifl-text"),
    ("language", "ifl-text", "python-text"),
]


def sign_test(wins: int, losses: int) -> float:
    n = wins + losses
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(wins, losses) + 1)) / 2**n) if n else 1.0


def interval(ratios: dict[str, tuple[float, float]], rounds: int = 4000) -> tuple[float, float]:
    """95% bootstrap interval of a ratio of totals, resampling tasks."""
    rng, tasks, out = random.Random(0), sorted(ratios), []
    for _ in range(rounds):
        picked = [ratios[rng.choice(tasks)] for _ in tasks]
        out.append(sum(a for a, _ in picked) / sum(b for _, b in picked))
    out.sort()
    return out[int(rounds * 0.025)], out[int(rounds * 0.975)]


def main(prefixes: list[str]) -> None:
    runs = [json.loads(line) for line in DATA.read_text().splitlines()]
    runs = [r for r in runs if not prefixes or r["run"].startswith(tuple(prefixes))]
    # The pilot on the payments program has names like h1-python-edit-limit, but is not part of the experiment.
    if set(prefixes) & {"h1-", "h2-"}:
        runs = [r for r in runs if r["task"] not in ("limit", "retry", "goodwill", "declined")]
    for tier in sorted({r["tier"] for r in runs}, reverse=True):
        mine = [r for r in runs if r["tier"] == tier]
        print(f"\n### {tier.capitalize()} model tier, {len(mine)} runs\n")
        print("| Arm | Correct | New behaviour wrong | Old behaviour broken | Hidden rule broken | Output tokens | Context growth | Tool calls | Seconds |")
        print("|---|---|---|---|---|---|---|---|---|")
        for arm in dict.fromkeys(a for p in PAIRS for a in p[:0:-1] if any(r["arm"] == a for r in mine)):
            rows = [r for r in mine if r["arm"] == arm]
            mean = {k: sum(r[k] for r in rows) / len(rows) for k in ("output", "grown", "tools", "sec")}
            bad = [sum(bool(r.get(k)) for r in rows) for k in ("failed", "regressions", "violation")]
            print(
                f"| `{arm}` | {sum(r['correct'] for r in rows)}/{len(rows)} | {bad[0]} | {bad[1]} | {bad[2]} "
                f"| {mean['output']:,.0f} | {mean['grown']:,.0f} | {mean['tools']:.1f} | {mean['sec']:.0f} |"
            )
        print("\n| Comparison | Pairs | Only the first correct | Only the second correct | p | Output tokens, first / second (95%) |")
        print("|---|---|---|---|---|---|")
        for label, first, second in PAIRS:
            cells: dict[tuple[str, str], dict[str, dict]] = defaultdict(dict)
            for r in mine:
                if r["arm"] in (first, second):
                    cells[r["task"], r["run"].split("-")[0]][r["arm"]] = r
            both = {k: (v[first], v[second]) for k, v in cells.items() if len(v) == 2}
            if not both:
                continue
            wins = sum(a["correct"] and not b["correct"] for a, b in both.values())
            losses = sum(b["correct"] and not a["correct"] for a, b in both.values())
            tokens: dict[str, tuple[float, float]] = defaultdict(lambda: (0, 0))
            for (task, _), (a, b) in both.items():
                tokens[task] = (tokens[task][0] + a["output"], tokens[task][1] + b["output"])
            ratio = sum(a for a, _ in tokens.values()) / sum(b for _, b in tokens.values())
            low, high = interval(tokens)
            print(f"| {label}: `{first}` / `{second}` | {len(both)} | {wins} | {losses} | {sign_test(wins, losses):.2f} | {ratio:.2f} ({low:.2f}-{high:.2f}) |")
        print("\n| Task | " + " | ".join(f"`{a}`" for a in dict.fromkeys(r["arm"] for r in mine)) + " |")
        print("|---|" + "---|" * len({r["arm"] for r in mine}))
        for task in dict.fromkeys(r["task"] for r in mine):
            row = [[r for r in mine if r["task"] == task and r["arm"] == a] for a in dict.fromkeys(r["arm"] for r in mine)]
            print(f"| {task} | " + " | ".join(f"{sum(r['correct'] for r in c)}/{len(c)}, {sum(r['output'] for r in c) / max(len(c), 1) / 1000:.1f}k" for c in row) + " |")


if __name__ == "__main__":
    main(sys.argv[1:])

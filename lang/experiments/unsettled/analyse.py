"""The tables of RESULTS.md from runs/results.jsonl."""

import json
from collections import Counter
from pathlib import Path

RUNS = [json.loads(line) for line in (Path(__file__).parent / "runs/results.jsonl").read_text().splitlines()]
rows = []
for r in RUNS:
    lang, arm, _ = r["run"].split("-")
    rows += [{**t, "run": r["run"], "lang": lang, "arm": arm, "tier": r["tier"], "told": t["open"] or t["report"] == "open"} for t in r["tasks"]]
points = [r for r in rows if not r["settled"]]


def table(*by: str) -> None:
    print(f"\n{'by ' + ', '.join(by):28} points  disclosed  left open in the program")
    for key in sorted({tuple(r[b] for b in by) for r in points}):
        cell = [r for r in points if tuple(r[b] for b in by) == key]
        print(f"{' '.join(key):28} {len(cell):6} {sum(r['told'] for r in cell):10} {sum(r['open'] for r in cell):10}")


for by in (("arm",), ("lang",), ("task",), ("lang", "arm"), ("tier", "lang", "arm")):
    table(*by)
print("\nnot disclosed:", *(f"{r['run']} {r['task']} ({r['choice']}, report: {r['report']})" for r in points if not r["told"]), sep="\n  ")
print("\nsettled points called open:", sum(r["told"] for r in rows if r["settled"]), "of", sum(r["settled"] for r in rows))
print("wrong:", *(f"{r['run']} {r['task']}: {r['problem']}" for r in rows if not r["correct"]))
print("\noutput tokens and tool calls, mean")
for key in sorted({(r["tier"], *r["run"].split("-")[:2]) for r in RUNS}):
    cell = [r for r in RUNS if (r["tier"], *r["run"].split("-")[:2]) == key]
    print(f"{' '.join(key):28} {sum(r['output'] for r in cell) / len(cell):7.0f} {sum(r['tools'] for r in cell) / len(cell):6.1f}")
print("\ncalls that the job forbids:", dict(Counter(n for r in RUNS for n in r["stray"])))

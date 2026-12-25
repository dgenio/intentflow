"""Tables of RESULTS.md from runs/results.jsonl."""
import json
from pathlib import Path
from statistics import mean

runs = [json.loads(line) for line in (Path(__file__).parent / "runs/results.jsonl").read_text().splitlines()]
ARMS = {"python-text": "`python`", "ifl-text": "`ifl`", "cells": "`cells`", "behaviours": "`behaviours`", "goals": "`goals`"}
TASKS = ("returns", "overbook", "prices", "again")


def cell(some):
    return f"{sum(r['correct'] for r in some)}/{len(some)}"


print("| Arm |", " | ".join(f"`{t}`" for t in TASKS), "| All | Smaller | Larger |\n|" + "---|" * 8)
for arm, name in ARMS.items():
    mine = [r for r in runs if r["arm"] == arm]
    print(f"| {name} |", " | ".join(cell([r for r in mine if r["task"] == t]) for t in TASKS), f"| **{cell(mine)}** |", " | ".join(cell([r for r in mine if r["tier"] == t]) for t in ("smaller", "larger")), "|")
for tier in ("smaller", "larger"):
    print(f"\n{tier}\n\n| Arm | Output tokens | per correct run | Context growth | Tool calls | Seconds |\n|" + "---|" * 6)
    for arm, name in ARMS.items():
        mine = [r for r in runs if r["arm"] == arm and r["tier"] == tier]
        good = sum(r["correct"] for r in mine)
        print(f"| {name} | {mean(r['output'] for r in mine):,.0f} | {sum(r['output'] for r in mine) / good:,.0f} | {mean(r['grown'] for r in mine):,.0f} | {mean(r['tools'] for r in mine):.1f} | {mean(r['seconds'] for r in mine):.0f} |")
print("\nwithout `again`:", {ARMS[a]: cell([r for r in runs if r["arm"] == a and r["task"] != "again"]) for a in ARMS})

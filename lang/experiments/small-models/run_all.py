"""python run_all.py STEPS [PROCESSES] [CONDITION...]: every run of the plan that results.jsonl does not have yet. Needs jax and numpy."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONDITIONS = ["tree", "stack", "register", "flow", "near", "bits", "whole", "habits-base", "habits-found", "habits-random", "habits-planted"]
steps, many, chosen = sys.argv[1], int((sys.argv[2:] or ["1"])[0]), sys.argv[3:] or CONDITIONS
out = HERE / "results.jsonl"
have = {(r["condition"], r["seed"]) for r in map(json.loads, out.read_text().splitlines())} if out.exists() else set()


def one(job):
    condition, seed = job
    got = subprocess.run([sys.executable, str(HERE / "learn.py"), condition, str(seed), steps], capture_output=True, text=True)
    if got.returncode:
        return print(condition, seed, "failed", got.stderr[-400:], flush=True)
    with out.open("a") as f:  # one short line, so writers do not mix
        f.write(got.stdout.splitlines()[-1] + "\n")


# Seed by seed, so that an early stop leaves whole pairs.
with ThreadPoolExecutor(many) as pool:
    list(pool.map(one, [(c, s) for s in range(1, 6) for c in chosen if (c, s) not in have]))

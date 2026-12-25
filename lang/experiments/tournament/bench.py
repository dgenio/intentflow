"""Workspaces and verdicts of the tournament. Tasks and judge are those of ../maintenance.

    python bench.py runtime
    python bench.py prepare ARM-TASK-N...
    python bench.py judge ARM-TASK-N...

T_WORK says where workspaces and the frozen tools go; keep it outside the repository.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(os.environ.get("T_WORK", HERE / "work"))
os.environ["IFL_RUNS"] = str(WORK / "runs")
sys.path.insert(0, str(HERE.parent / "maintenance"))
import bench  # noqa: E402

ARMS = {"python": "python-text", "ifl": "ifl-text", "cells": "cells", "behaviours": "behaviours", "goals": "goals"}
TASKS = ("returns", "overbook", "prices", "again")
MORE = """The only tool you may call besides the file and shell tools is `SubagentHandback`, once, for the final report.
Never call a tool whose name begins with `mcp__`. Nobody can answer questions while you work.
"""


def prepare(run: str) -> Path:
    arm, task, _ = run.split("-")
    work = bench.prepare(ARMS[arm], task, f"t-{run}")
    start = work / "START.md"
    start.write_text(start.read_text() + MORE)
    return work


def judge(run: str) -> dict:
    env = {**os.environ, "IFL_LANG": str(WORK / "rt")}
    got = subprocess.run([sys.executable, str(HERE.parent / "maintenance/bench.py"), "judge", f"t-{run}"], capture_output=True, text=True, env=env)
    return json.loads(got.stdout) if got.returncode == 0 else {"run": run, "correct": False, "error": got.stderr[-400:]}


if __name__ == "__main__":
    command, *runs = sys.argv[1:]
    if command == "runtime":
        bench.refresh_runtime()
    for name in runs:
        print(prepare(name) if command == "prepare" else json.dumps(judge(name)))

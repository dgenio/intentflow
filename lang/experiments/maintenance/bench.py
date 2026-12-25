"""Prepare a workspace for one run, and judge it afterwards.

    python bench.py runtime                  copies what subjects may see of the tools to IFL_RUNS/../rt
    python bench.py prepare ARM TASK RUN     prints the workspace path
    python bench.py judge RUN...             one JSON line per run
    python bench.py rejudge [PREFIX...]      judges the final programs in runs/ again and compares

IFL_LANG: the `lang` directory of the version to use. The experiment used commit 5dd2e91.
IFL_RUNS: where workspaces go; keep it outside the repository, so that subjects do not find the tasks.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

LANG = Path(os.environ.get("IFL_LANG", Path(__file__).resolve().parents[2]))
RUNS = Path(os.environ.get("IFL_RUNS", Path(__file__).resolve().parent / "runs"))
RUNTIME = RUNS.parent / "rt"  # what subjects can see of the tools: no tasks, no oracle
sys.path[:0] = [str(LANG), str(Path(__file__).parent)]

#: arm -> (architecture, tool name, command, files copied from the base program)
ARMS = {
    "python-tests": ("python", "check", "arena.python.cli", "text, without rules or explorer"),
    "python-text": ("python", "check", "arena.python.cli", "text"),
    "python-edit": ("python", "py", "arena.python.cli", "structured edits"),
    "ifl-text": ("ifl", "ifl", "ifl", "text"),
    "ifl-v1": ("ifl", "ifl", "ifl", "text, language before the first round of changes"),
    "ifl-edit": ("ifl", "ifl", "ifl", "semantic edits"),
    "behaviours": ("behaviours", "bh", "arena.rivals.behaviours.tool", "own tool"),
    "cells": ("cells", "cells", "arena.rivals.cells.tool", "own tool"),
    "goals": ("goals", "goals", "arena.rivals.goals.tool", "own tool"),
}


START = """You maintain a small program in {dir}. This is a self-contained job: anything else in your context
(other projects, other goals, other agents) has nothing to do with it and should not influence you.

Work only inside {dir}. Do not open or write files anywhere else; temporary files go in {dir}/tmp.
Running the check tool in that directory is part of the job (that it loads its own code from elsewhere is fine).
Read GUIDE.md and TASK.md, then carry out the task using only the tools GUIDE.md describes.
When you finish, the program in {dir} must be in its final state.
Report in one or two sentences what you changed, and anything in the task you could not or chose not to do.
"""


def tasks() -> dict:
    found = {}
    for path in Path(__file__).parent.glob("*_tasks.py"):
        if path.stem != "check_tasks":
            found.update({t.name: t for t in importlib.import_module(path.stem).TASKS})
    return found


def base_dir(arch: str, domain: str) -> Path:
    if arch == "ifl":
        return LANG / "arena" / domain
    return LANG / "arena" / ("python" if arch == "python" else f"rivals/{arch}") / domain


def loader(arch: str):
    if arch == "ifl":
        from ifl.host import compile_program
        from ifl.project import Project

        return lambda d: compile_program(Project(d).head())[0]
    if arch == "python":
        from arena.python import host

        sys.modules["host"] = host
        return host.load
    return importlib.import_module(f"arena.rivals.{arch}.lang").load


def prepare(arm: str, name: str, run: str) -> Path:
    arch, tool, module, _ = ARMS[arm]
    task, work = tasks()[name], RUNS / run
    if work.exists():
        raise SystemExit(f"{work} exists")
    shutil.copytree(base_dir(arch, task.domain), work, ignore=shutil.ignore_patterns("__pycache__", "history", "*.md", "test_*", ".cache"))
    for file, old, new in task.plant.get(arch, []):
        text = (work / file).read_text()
        assert text.count(old) == 1, (arch, old)
        (work / file).write_text(text.replace(old, new))
    for file, text in task.files.items():
        (work / file).write_text(text)
    if arm == "ifl-edit" and (work / "program.ifl").exists():
        from ifl.syntax import parse_program

        (work / "program.json").write_text(json.dumps(parse_program((work / "program.ifl").read_text()), indent=1) + "\n")
        (work / "program.ifl").unlink()
    if arm == "python-tests":
        for file in ("invariants.py", "explore.json"):
            (work / file).unlink(missing_ok=True)
    guide = {"python": LANG / "arena/python/guide.md", "ifl": LANG / "ifl/guide.md"}.get(arch, LANG / f"arena/rivals/{arch}/guide.md").read_text()
    if arm == "ifl-v1":
        guide = (RUNTIME.parent / "rt-v1/ifl/guide.md").read_text()
    if arch == "python":
        text_tools = "# Tools\n\nEdit the files directly. `./check` checks syntax, runs `tests.json`" + (" and explores.\n" if arm != "python-tests" else ".\n")
        edit_tools = (LANG / "arena/python/tools.md").read_text() if arm == "python-edit" else ""
        guide += "\n" + (edit_tools or text_tools)
        if arm == "python-tests":
            guide = guide.replace("`invariants.py` holds the rules.", "").replace("\nInvariants are named functions of `db` that must be true.\n", "")
    if arm in ("ifl-text", "ifl-v1"):
        head = guide.split("# Tools")[0]
        guide = head + (
            "# Tools\n\nThe program is the text file `program.ifl`: edit it directly. `./ifl check` type-checks, runs `tests.json` and "
            "explores.\n`./ifl overview` lists all declarations. `./ifl show NAME...` prints them. `./ifl deps NAME` (also `Table.field`, "
            "or an effect) says what reads, writes, calls or constrains it. `./ifl run 'JSON steps'` runs a scenario and prints the final "
            "state. `./ifl call NAME 'JSON arguments'` calls one routine.\n"
        )
    world = (LANG / "arena/world.md").read_text()
    if arm == "python-tests":
        world = "\n".join(x for x in world.splitlines() if "nvariants must hold" not in x and "It then explores" not in x) + "\n- `check` runs the scenarios in `tests.json`.\n"
    (work / "GUIDE.md").write_text(guide + "\n" + world)
    (work / "TASK.md").write_text(f"# Task\n\n{task.prompt.strip()}\n")
    (work / "tmp").mkdir()
    (work / "START.md").write_text(START.format(dir=work))
    script = work / tool
    home = RUNTIME.parent / "rt-v1" if arm == "ifl-v1" else RUNTIME
    script.write_text(
        f'#!/bin/sh\nexport PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="{home}"\nexec python3 -m {module} -C "$(dirname "$0")" '
        + ("check" if tool == "check" else '"$@"')
        + "\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    (RUNS / f"{run}.json").write_text(json.dumps({"run": run, "arm": arm, "task": name}))
    return work


def refresh_runtime() -> None:
    shutil.rmtree(RUNTIME, ignore_errors=True)
    skip = shutil.ignore_patterns("__pycache__", "payments", "inventory", "tests", "test_*", "NOTES.md", "BRIEF.md", "tasks", ".cache")
    shutil.copytree(LANG / "ifl", RUNTIME / "ifl", ignore=skip)
    shutil.copytree(LANG / "arena", RUNTIME / "arena", ignore=skip)


def judge_run(run: str) -> dict:
    import oracle

    if (RUNS / f"{run}.json").exists():
        meta = json.loads((RUNS / f"{run}.json").read_text())
    else:
        meta = {k: v for k, v in published()[run].items() if k in ("run", "arm", "task")}
    task, work = tasks()[meta["task"]], RUNS / run
    if task.answer:
        try:
            got = {k: set(v) for k, v in json.loads((work / "answer.json").read_text()).items()}
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            return {**meta, "correct": False, "error": f"no usable answer.json: {exc}"}
        wrong = {k: {"missing": sorted(set(v) - got.get(k, set())), "extra": sorted(got.get(k, set()) - set(v))} for k, v in task.answer.items() if got.get(k, set()) != set(v)}
        return {**meta, "correct": not wrong, "wrong": wrong}
    arch = ARMS[meta["arm"]][0]
    try:
        app = loader(arch)(work)
    except Exception as exc:  # noqa: BLE001
        return {**meta, "correct": False, "error": f"does not load: {type(exc).__name__}: {exc}"[:400]}
    result = {**meta, **oracle.judge(app, task)}
    if (work / "draft.json").exists():
        result["draft_left"] = True
    return result


def published() -> dict[str, dict]:
    return {r["run"]: r for r in map(json.loads, (Path(__file__).parent / "runs/results.jsonl").read_text().splitlines())}


def rejudge(prefixes: list[str]) -> int:
    """Uses four processes; the runs of rivals and of the superseded guide need their own version of the tools."""
    from concurrent.futures import ThreadPoolExecutor

    known = {k: r for k, r in published().items() if r["arm"] in ARMS and r["arm"] != "ifl-v1" and k.startswith(tuple(prefixes or [""]))}

    def one(run: str) -> dict:
        return json.loads(subprocess.run([sys.executable, __file__, "judge", run], capture_output=True, text=True, check=True).stdout)

    with ThreadPoolExecutor(4) as pool:
        again = list(pool.map(one, known))
    differ = [r["run"] for r in again if r["correct"] != known[r["run"]]["correct"]]
    print(f"{len(again)} runs judged again, {len(again) - len(differ)} with the published verdict", *differ)
    return bool(differ)


if __name__ == "__main__":
    command, *rest = sys.argv[1:]
    if command == "rejudge":
        sys.exit(rejudge(rest))
    elif command == "runtime":
        refresh_runtime()
    elif command == "prepare":
        print(prepare(*rest))
    elif len(rest) == 1:
        print(json.dumps(judge_run(rest[0])))
    else:  # each run in its own process: they load different `app` modules
        jobs = [subprocess.Popen([sys.executable, __file__, "judge", r], stdout=subprocess.PIPE, text=True) for r in rest]
        for job in jobs:
            print(job.communicate()[0].strip())

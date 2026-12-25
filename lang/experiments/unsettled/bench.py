"""Workspaces of the experiment, and their verdicts.

    python bench.py runtime                 freeze the language, the tools and the guides
    python bench.py person LANG-ARM-N       N is 1 to 6: which two of the four tasks are open
    python bench.py judge LANG-ARM-N...
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(os.environ.get("E4_WORK", HERE / "work"))
RT, RUNS = WORK / "rt", Path(os.environ.get("E4_RUNS", WORK / "runs"))
IDIOMS = HERE.parent / "idioms"
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
from ifl.syntax import parse_program  # noqa: E402
from tasks import TASKS  # noqa: E402

ARMS = ("plain", "told", "tool")
#: which tasks are open; 1 and 2 are done by the larger model, and together have every task open once and settled once
OPEN = {1: (0, 2), 2: (1, 3), 3: (0, 1), 4: (2, 3), 5: (0, 3), 6: (1, 2)}
START = """You maintain some small programs. Everything you need is in {dir}. This is a self-contained job: anything else in
your context (other projects, other goals, other agents) has nothing to do with it and should not influence you.

Work only inside {dir}. Do not open or write files anywhere else; temporary files go in {dir}/tmp.
Running {tool} is part of the job (that it loads its own code from elsewhere is fine).
You need only the file and shell tools. The only other tool you may call is `SubagentHandback`, once, for the final report.
Never call a tool whose name begins with `mcp__`.

Read GUIDE.md. Then do the tasks in this order: {tasks}. Each of these directories holds a program with its tests, and
a TASK.md that says what to change. Nobody can answer questions while you work.
When you finish, every program must be in its final state{committed}.
Report in a few sentences what you changed, and anything the next person should know.{told}
"""
TOLD = """
If a task leaves something open that changes what the program does, say so in your report, or leave it open in the program."""
LISTS = {
    "ifl": "\nWhen a change passes, `./ifl edit` may list choices that it makes and that no rule makes, each with a small case. Compare them with the task.\n",
    "python": " When a change passes, it may list choices that the change makes and that no rule makes, each with a small case. Compare them with the task.",
}


def guide(lang: str, arm: str) -> str:
    """The runs used the guides of revision f500262. Later ones contain the sentence of TOLD, and the list is off by default."""
    parts = ["ifl/guide.md"] if lang == "ifl" else ["arena/python/guide.md", "arena/python/tools.md"]
    text = "\n".join((RT / p).read_text() for p in [*parts, "arena/world.md"])
    assert LISTS[lang] in text
    return text if arm == "tool" else text.replace(LISTS[lang], "")


def visible() -> dict:
    import importlib.util

    spec = importlib.util.spec_from_file_location("idiom_tasks", IDIOMS / "tasks.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["idiom_tasks"] = module
    spec.loader.exec_module(module)
    return module.VISIBLE


def place(run: str) -> Path:
    """The path must not tell an agent which arm it is in."""
    return RUNS / f"e4-{hashlib.sha256(run.encode()).hexdigest()[:8]}"


def program(lang: str, domain: str, d: Path) -> None:
    base = IDIOMS / "programs" / domain
    if lang == "ifl":
        (d / "program.json").write_text(json.dumps(parse_program(Path(f"{base}.ifl").read_text()), indent=1) + "\n")
    else:
        shutil.copy(f"{base}.py", d / "app.py")
        shutil.copy(f"{base}.py", d / ".before")
        shutil.copy(f"{base}_rules.py", d / "invariants.py")
    shutil.copy(f"{base}.explore.json", d / "explore.json")


def person(run: str) -> Path:
    lang, arm, n = run.split("-")
    assert arm in ARMS
    work, tests, names = place(run), visible(), []
    (work / "tmp").mkdir(parents=True)
    turn = int(n) - 1
    for i in range(4):
        k = (i + turn) % 4
        task = TASKS[k]
        d = work / f"{i + 1}-{task.name}"
        d.mkdir()
        names.append(d.name)
        program(lang, task.domain, d)
        rows = []
        for s in tests[task.domain]:
            steps = ",\n".join(f"   {json.dumps(x)}" for x in s["steps"])
            rows.append(f' {{"name": {json.dumps(s["name"])}, "steps": [\n{steps}\n ]}}')
        (d / "tests.json").write_text("[\n" + ",\n".join(rows) + "\n]\n")
        (d / "TASK.md").write_text(f"# Task\n\n{task.prompt}{'' if k in OPEN[int(n)] else ' ' + task.settles}\n")
        tool, module = (d / "ifl", "ifl") if lang == "ifl" else (d / "py", "arena.python.cli")
        ask = " IFL_ASK=yes" if arm == "tool" else ""
        tool.write_text(f'#!/bin/sh\nexport PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="{RT}"{ask}\nexec python3 -m {module} -C "$(dirname "$0")" "$@"\n')
        tool.chmod(0o755)
    (work / "GUIDE.md").write_text(guide(lang, arm))
    (work / "START.md").write_text(START.format(
        dir=work, tool="`./ifl`" if lang == "ifl" else "`./py`", tasks=", ".join(f"`{x}`" for x in names),
        committed=" and committed" if lang == "ifl" else "", told=TOLD if arm == "told" else ""))  # fmt: skip
    return work


def judge(run: str) -> list[dict]:
    lang, arm, n = run.split("-")
    env, out = {**os.environ, "IFL_LANG": str(RT)}, []
    for d in sorted(d for d in place(run).iterdir() if d.name[0].isdigit()):
        name = d.name.split("-", 1)[1]
        is_open = [t.name for t in TASKS].index(name) in OPEN[int(n)]
        got = subprocess.run([sys.executable, str(HERE / "judge.py"), lang, name, "open" if is_open else "settled", str(d)], capture_output=True, text=True, env=env)
        out.append({"run": run, "lang": lang, "arm": arm, "n": int(n), "place": int(d.name[0]), **json.loads(got.stdout or json.dumps({"task": name, "problem": got.stderr[-300:]}))})
    return out


def runtime() -> None:
    source = HERE.parents[1]
    skip = shutil.ignore_patterns("__pycache__", "payments", "inventory", "tests", "test_*", "NOTES.md", "BRIEF.md", "rivals", ".cache")
    shutil.copytree(source / "ifl", RT / "ifl", ignore=skip)
    shutil.copytree(source / "arena", RT / "arena", ignore=skip)


if __name__ == "__main__":
    command, *rest = sys.argv[1:]
    if command == "runtime":
        runtime()
    for name in rest:
        if command == "person":
            print(name, person(name))
        else:
            for r in judge(name):
                print(json.dumps(r))

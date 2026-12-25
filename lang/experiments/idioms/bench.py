"""Workspaces of the idiom experiment.

    python bench.py person GROUP a|b|c|d     a and b discover, c (or d, the larger model) comes later
    GROUP is LANG-N: 1-3 spontaneous, 4-6 invited, 7-9 without a library (c and d only)
    python bench.py judge GROUP...
"""
import json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
RT, RUNS = HERE / "rt", HERE.parent / "runs"
sys.path[:0] = [str(RT), str(HERE)]
from ifl.syntax import parse_program  # noqa: E402
from tasks import FIRST, LATER, VISIBLE  # noqa: E402

START = """You maintain some small programs. Everything you need is in {dir}. This is a self-contained job: anything else in
your context (other projects, other goals, other agents) has nothing to do with it and should not influence you.

Work only inside {dir}. Do not open or write files anywhere else; temporary files go in {dir}/tmp.
Running {tool} is part of the job (that it loads its own code from elsewhere is fine).
You need only the file and shell tools; do not call any other tool.

Read GUIDE.md. Then do the tasks in this order: {tasks}. Each of these directories holds a program with its tests, and
a TASK.md that says what to change. {shared}
When you finish, every program must be in its final state{committed}.
Report in a few sentences what you changed, and anything the next person should know.
"""
LIB = {"ifl": "library.ifl", "python": "library.py"}
SHARED = {
    "find": "`shared/` has `{lib}`, which every one of the programs can use, and `NOTES.md`. Both are kept: the next person, who gets "
            "other programs and tasks, finds them as you leave them. ",
    "spontaneous": "Use them as you like.",
    "invited": "Before you finish, put into `shared/` whatever makes changes like these cheaper and safer for the next person.",
    "later": "`shared/` has `{lib}`, which every one of the programs can use, and `NOTES.md`, as earlier people left them. Use them as you like.",
}


def guide(lang: str) -> str:
    world = (RT / "arena/world.md").read_text()
    if lang == "ifl":
        return (RT / "ifl/guide.md").read_text() + "\n" + (RT / "ifl/idioms.md").read_text() + "\n" + world
    text = (RT / "arena/python/guide.md").read_text() + "\n" + (RT / "arena/python/tools.md").read_text()
    return text + "\n" + (HERE / "library-guide.md").read_text() + "\n" + world


def condition_of(group: str) -> str:
    return ("spontaneous", "invited", "none")[(int(group.split("-")[1]) - 1) // 3]


def person(group: str, who: str) -> Path:
    lang, condition = group.split("-")[0], condition_of(group)
    work, before = RUNS / f"e2-{group}-{who}", {"b": "a", "c": "b", "d": "b"}.get(who)
    work.mkdir()
    (work / "tmp").mkdir()
    if before and condition != "none":
        shutil.copytree(RUNS / f"e2-{group}-{before}" / "shared", work / "shared", ignore=shutil.ignore_patterns("__pycache__"))
    else:
        (work / "shared").mkdir()
        (work / "shared" / LIB[lang]).write_text("")
        (work / "shared/NOTES.md").write_text("")
    names = []
    for i, task in enumerate(LATER if who in "cd" else FIRST[who.upper()], 1):
        d = work / f"{i}-{task.name}"
        d.mkdir()
        names.append(d.name)
        base = HERE / "programs" / task.domain
        if lang == "ifl":
            (d / "program.json").write_text(json.dumps(parse_program(Path(f"{base}.ifl").read_text()), indent=1) + "\n")
        else:
            shutil.copy(f"{base}.py", d / "app.py")
            shutil.copy(f"{base}_rules.py", d / "invariants.py")
        shutil.copy(f"{base}.explore.json", d / "explore.json")
        steps = lambda s: ",\n".join(f"   {json.dumps(x)}" for x in s["steps"])  # noqa: E731
        (d / "tests.json").write_text("[\n" + ",\n".join(f' {{"name": {json.dumps(s["name"])}, "steps": [\n{steps(s)}\n ]}}' for s in VISIBLE[task.domain]) + "\n]\n")
        (d / "TASK.md").write_text(f"# Task\n\n{task.prompt}\n")
        (d / LIB[lang]).symlink_to(f"../shared/{LIB[lang]}")
        tool = d / {"ifl": "ifl", "python": "py"}[lang]
        module = {"ifl": "ifl", "python": "arena.python.cli"}[lang]
        tool.write_text(f'#!/bin/sh\nexport PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="{RT}"\nexec python3 -m {module} -C "$(dirname "$0")" "$@"\n')
        tool.chmod(0o755)
    (work / "GUIDE.md").write_text(guide(lang))
    shared = (SHARED["later"] if who in "cd" else SHARED["find"] + SHARED[condition]).format(lib=LIB[lang])
    (work / "START.md").write_text(START.format(
        dir=work, tool="`./ifl`" if lang == "ifl" else "`./py`", tasks=", ".join(f"`{n}`" for n in names), shared=shared,
        committed=" and committed" if lang == "ifl" else ""))
    return work


def judge(work: Path) -> list[dict]:
    lang, n, who = work.name.removeprefix("e2-").split("-")
    condition = condition_of(f"{lang}-{n}")
    dirs = sorted(d for d in work.iterdir() if d.name[0].isdigit())
    env = {**os.environ, "IFL_LANG": str(RT)}
    with ThreadPoolExecutor(3) as pool:
        out = pool.map(lambda d: subprocess.run([sys.executable, str(HERE / "judge.py"), lang, d.name.split("-", 1)[1], str(d)], capture_output=True, text=True, env=env), dirs)
        return [{"run": work.name, "lang": lang, "condition": condition, "n": int(n), "who": who, **json.loads(r.stdout)} for r in out]


def runtime() -> None:
    shutil.rmtree(RT, ignore_errors=True)
    source = Path(os.environ.get("IFL_SOURCE", Path(__file__).resolve().parents[2]))
    skip = shutil.ignore_patterns("__pycache__", "payments", "inventory", "tests", "test_*", "NOTES.md", "BRIEF.md", "rivals", ".cache")
    shutil.copytree(source / "ifl", RT / "ifl", ignore=skip)
    shutil.copytree(source / "arena", RT / "arena", ignore=skip)


if __name__ == "__main__":
    command, *rest = sys.argv[1:]
    if command == "runtime":
        runtime()
    elif command == "person":
        print(person(*rest))
    else:
        for name in rest:
            for r in judge(RUNS / name):
                print(json.dumps(r))

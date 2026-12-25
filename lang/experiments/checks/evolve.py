"""Workspaces, selection and scores of the experiment. See PROTOCOL.md.

    python evolve.py sets                         draw the sets and build their graphs
    python evolve.py prepare RUN [LIBRARY]        a workspace for one agent, with the checks it inherits
    python evolve.py select LIBRARY RUN...        build a library from what these agents left (and from what they inherited)
    python evolve.py final LIBRARY...             score libraries on the programs that no agent saw

C_WORK says where sets and libraries go, C_RUNS where the workspaces go; keep both outside the repository, and apart.
"""

import json
import os
import pickle
import random
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LANG = HERE.parents[1]
WORK = Path(os.environ.get("C_WORK", HERE / "work"))
RUNS = Path(os.environ.get("C_RUNS", WORK / "runs"))
sys.path[:0] = [str(HERE), str(LANG), str(HERE.parent / "maintenance")]

START = """Work in the directory {work}. Read GUIDE.md there first.

Programs that keep records in tables and act on the outside world are changed again and again. `programs/` holds changed programs. Some are wrong, although
their own tests and rules passed.

Your job: write checks that find such mistakes. They will be used on programs about other things, written in other languages, that you cannot see. There, a
false alarm costs more than a missed mistake.
{inherited}
Leave at most three new or changed checks. Each must raise no false alarm on the programs in `programs/` and catch at least one wrong program that no other
check catches. A check that rests on a general reason is worth more than one that fits these programs. Many of the wrong programs cannot be found without
knowing the task; leave those.

Stay in this directory, and put temporary files into `tmp/`. When you are done, report which checks you leave, and why they should hold for programs that you
have not seen. The only tool you may call besides the file and shell tools is `SubagentHandback`, once, for that report. Never call a tool whose name begins
with `mcp__`. Nobody can answer questions while you work.
"""
INHERITED = """
`checks/` holds what others before you left, with their scores in `checks/SCORES.txt`. You may keep, repair, combine or delete these checks. What they already
catch needs no second check.
"""
#: The start of the exploration is that of the domain's own explore.json; the cinema was written from nothing and has none.
SAMPLES = {"inventory": {"extra": [0, 1], "price": [10, 3]}, "payments": {"limit": [6, 0]}, "cinema": {"title": ["x"], "seats": [1, 2], "amount": [5]}}
CINEMA = [{"call": "add_show", "args": {"title": "jaws", "seats": 3}}]
MAIN = ("program.ifl", "app.py", "program.rules", "program.cells", "program.goals")


def readable(files: dict[str, str]) -> str:
    if "program.json" in files:
        from ifl.syntax import KINDS, print_program

        return print_program({**{kind: {} for kind in KINDS}, **json.loads(files["program.json"])})  # older ones lack newer kinds
    return "\n".join(files[name] for name in MAIN if name in files)


def before(item: dict) -> tuple[str, dict[str, str]] | None:
    if item["domain"] == "cinema":
        return None
    place = {"ifl": ".", "python": "python"}.get(item["language"], f"rivals/{item['language']}")
    return item["language"], {p.name: p.read_text() for p in (LANG / "arena" / place / item["domain"]).iterdir() if p.is_file()}


def build(job: tuple[dict, str]) -> str | None:
    import graph

    item, folder = job
    own = LANG / "arena" / item["domain"] / "explore.json"
    base = json.loads(own.read_text()) if own.exists() else {"seed": CINEMA, "samples": {}}
    config = {"seed": base["seed"], "samples": {**base["samples"], **SAMPLES[item["domain"]]}}
    try:
        old = before(item)
        pair = graph.explore(item["language"], item["files"], config), old and graph.explore(*old, config)
    except Exception as exc:  # noqa: BLE001
        return f"{item['id']}: {type(exc).__name__}: {exc}"
    (WORK / "sets" / folder / f"{item['id']}.graph").write_bytes(pickle.dumps(pair))
    return None


def sets() -> None:
    import bench

    rows = [json.loads(line) for name in ("corpus", "planted-1", "planted-2") for line in (HERE / f"{name}.jsonl").read_text().splitlines()]
    random.Random(5).shuffle(rows)
    pick = lambda ours, planted, wrong: [r for r in rows if (r["domain"] == "inventory") == ours and r["planted"] == planted and r["wrong"] == wrong]  # noqa: E731
    planted, right = pick(True, True, True), pick(True, False, False)
    chosen = {
        "training": [*pick(True, False, True), *planted[:30], *right[:40]],
        "same": [*planted[30:], *right[40:]],
        "other": [*pick(False, False, True), *pick(False, True, True)[:40], *pick(False, False, False)],
    }
    for folder, items in chosen.items():
        place = WORK / "sets" / folder
        place.mkdir(parents=True, exist_ok=True)
        missing = [(i, folder) for i in items if not (place / f"{i['id']}.graph").exists()]
        with ProcessPoolExecutor(3) as pool:
            for problem in filter(None, pool.map(build, missing)):
                print(folder, problem)
        about = ("wrong", "planted", "language", "domain", "task", "complaint", "line")
        index = {i["id"]: {**{k: i.get(k) for k in about}, "task_text": bench.tasks()[i["task"]].prompt, "source": readable(i["files"])} for i in items if (place / f"{i['id']}.graph").exists()}
        (place / "index.json").write_text(json.dumps(index))
        print(folder, sum(i["wrong"] for i in index.values()), "wrong,", sum(not i["wrong"] for i in index.values()), "right")


def prepare(run: str, library: str | None = None) -> Path:
    work = RUNS / run
    (work / "tmp").mkdir(parents=True)
    (work / "checks").mkdir()
    for name in ("graph.py", "score.py", "show.py"):
        shutil.copy(HERE / name, work)
    shutil.copy(HERE / "guide.md", work / "GUIDE.md")
    # The graph module finds the languages beside it instead of two directories up.
    text = (work / "graph.py").read_text()
    (work / "graph.py").write_text(text.replace("Path(__file__).resolve().parents[2]", 'Path(__file__).resolve().parent / "lib"'))
    for part in ("ifl", "arena"):
        shutil.copytree(LANG / part, work / "lib" / part, ignore=shutil.ignore_patterns("__pycache__", "test_*", "*.md", "payments", "blank"))
    # The explorer has a check of ours that these agents should find for themselves, or not.
    world = work / "lib/ifl/world.py"
    text = world.read_text()
    text = text[: text.index("class _Progress:")] + text[text.index("def _args(") :]
    text = text.replace("settled = _Progress(app, calls, search, bounds.fuel) if progress else None", "settled = None")
    world.write_text(text.replace(" or, with `progress`, leaves a row stuck", ""))
    # A copy, because a link would show where the unseen programs are.
    shutil.copytree(WORK / "sets/training", work / "programs")
    if library:
        for path in (WORK / "libraries" / library).iterdir():
            shutil.copy(path, work / "checks")
    (work / "START.md").write_text(START.format(work=work, inherited=INHERITED if library else ""))
    return work


def scored(place: Path, folder: str) -> dict:
    """In a process of its own, because checks come from agents and may do anything to the modules around them."""
    code = "import json, sys, score; from pathlib import Path; print('\\n' + json.dumps(score.score(score.checks([], Path(sys.argv[1])), Path(sys.argv[2]))))"
    got = subprocess.run([sys.executable, "-c", code, str(place), str(WORK / "sets" / folder)], cwd=HERE, capture_output=True, text=True, check=True, timeout=3000)
    return json.loads(got.stdout.splitlines()[-1])


def select(library: str, runs: list[str]) -> None:
    """The rule of the protocol: no false alarm in training, then the check that adds most, until none adds any."""
    pool = WORK / "pools" / library
    pool.mkdir(parents=True)
    for run in runs:
        for path in sorted((RUNS / run / "checks").glob("*.py")):
            shutil.copy(path, pool / f"{path.stem}__{run.replace('-', '_')}.py")
    results = scored(pool, "training")
    left = {n: set(r["caught"]) for n, r in results.items() if not r["false"] and not r["errors"]}
    place, lines, have = WORK / "libraries" / library, [], set()
    place.mkdir(parents=True)
    while left:
        # Of equals, the shorter one.
        name = min(left, key=lambda n: (-len(left[n] - have), (pool / f"{n}.py").stat().st_size, n))
        new = left.pop(name) - have
        if not new:
            break
        have |= new
        short = name.split("__")[0]
        target = place / f"{short}.py"
        if target.exists():
            target = place / f"{short}_{len(lines)}.py"
        shutil.copy(pool / f"{name}.py", target)
        lines.append(f"{target.stem}: catches {len(results[name]['caught'])} wrong programs, {len(new)} of them caught by no check above; no false alarms")
    (place / "SCORES.txt").write_text("\n".join(lines) + "\n")
    print(library, f"{len(lines)} checks of {len(results)}, {len(have)} caught;", "out:", {n: f"{len(r['false'])} false, {len(r['errors'])} errors" for n, r in results.items() if r["false"] or r["errors"]})


def final(libraries: list[str]) -> None:
    for library in libraries:
        place = WORK / "libraries" / library
        out = {folder: scored(place, folder) for folder in ("training", "same", "other")}
        (WORK / f"final-{library}.json").write_text(json.dumps(out))
        for folder, results in out.items():
            index = json.loads((WORK / "sets" / folder / "index.json").read_text())
            hit = lambda kind: {p for r in results.values() for p in r[kind]}  # noqa: E731
            count = lambda **want: sum(all(a[k] == v for k, v in want.items()) for a in index.values())  # noqa: E731
            mine = sum(not index[p]["planted"] for p in hit("caught"))
            print(f"{library:12} {folder:8} caught {len(hit('caught'))}/{count(wrong=True)} (by agents {mine}/{count(wrong=True, planted=False)}), false alarms {len(hit('false'))}/{count(wrong=False)}")


if __name__ == "__main__":
    command, *rest = sys.argv[1:]
    if command == "sets":
        sets()
    elif command == "prepare":
        print(prepare(*rest))
    elif command == "select":
        select(rest[0], rest[1:])
    else:
        final(rest)

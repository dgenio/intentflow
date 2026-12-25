"""Changed programs, right and wrong, for finding and testing checks.

    python corpus.py agents                  programs that agents wrote in earlier experiments, with their verdicts
    python corpus.py planted SEED N OURS     correct IFL programs with one small mistake that their own tests, rules and explorer do not
                                             notice, but the hidden judge does

OURS is inventory or other. They write corpus.jsonl and planted-SEED.jsonl: {id, domain, task, wrong, planted, language, complaint, files, line}.
"""

import json
import random
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent / "maintenance"), str(HERE.parent / "stuck")]
import bench  # noqa: E402
import oracle  # noqa: E402
from ifl.edit import apply  # noqa: E402
from ifl.host import compile_program  # noqa: E402
from ifl.project import Project, check_app  # noqa: E402
from ifl.syntax import print_statement, walk  # noqa: E402
from ifl.world import run_scenario  # noqa: E402

FILE = HERE / "corpus.jsonl"
DOMAINS = {"tickets": "cinema"}
SWAPS = [
    ("==", "!="), ("!=", "=="), ("<=", "<"), (">=", ">"), ("<", "<="), (">", ">="), ("+", "-"), ("-", "+"), (" and ", " or "), (" or ", " and "),
    ("all(", "any("), ("any(", "all("), ("max(", "min("), ("min(", "max("), ("not ", ""), ("true", "false"), ("false", "true"), ("1", "2"), ("0", "1"),
]  # fmt: skip


def complaint(verdict: dict) -> list[str]:
    said = [*verdict["failed"], *verdict["regressions"], *([verdict["violation"]] if verdict["violation"] else [])]
    return said + [f"{name} is missing" for name in verdict["missing"]]


def agents():
    """Final programs of the runs whose task has a hidden exploration, so that states matter."""
    import scan

    for _, run, language, task, correct, files in scan.programs():
        meta = bench.tasks()[task]
        if not meta.explore or meta.domain not in ("inventory", "payments", "blank"):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in files.items():
                Path(tmp, name).write_text(text)
            try:
                app = bench.loader(language)(Path(tmp))
            except Exception:  # noqa: BLE001
                continue
            verdict = oracle.judge(app, meta)
        assert verdict["correct"] == correct, run
        keep = {n: t for n, t in files.items() if n.startswith(("program.", "app.py", "invariants.py", "found.json", "explore.json", "tests.json"))}
        yield {"id": run, "domain": DOMAINS.get(task, meta.domain), "task": task, "wrong": not correct, "planted": False, "language": language, "complaint": complaint(verdict), "files": keep}


def planted(seed: int, most: int, ours: str):
    rng, done = random.Random(seed), set()
    source = [r for r in map(json.loads, FILE.read_text().splitlines()) if r["language"] == "ifl" and not r["wrong"] and (r["domain"] == "inventory") == (ours == "inventory")]
    found = 0
    for _ in range(200 * most):
        if found == most:
            return
        base = rng.choice(source)
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in base["files"].items():
                Path(tmp, name).write_text(text)
            program = Project(tmp).head()
            kind = rng.choice(("operations", "operations", "functions"))
            name = rng.choice(list(program[kind]))
            stmt = rng.choice(list(walk(program[kind][name]["body"]))) if program[kind][name].get("body") else None
            if stmt is None:
                continue
            line = print_statement(stmt).splitlines()[0]
            values = [(v, w) for e in program["enums"].values() for v in e["variants"] for w in e["variants"] if v != w]
            old, new = rng.choice([s for s in SWAPS + values if line.count(s[0]) == 1] or [("", "")])
            edit = f"delete {name}/{stmt['id']}" if rng.random() < 0.25 or not old else f"set {name}/{stmt['id']} {old} => {new}"
            if (base["domain"], edit, line) in done:
                continue
            done.add((base["domain"], edit, line))
            word, _, at = edit.partition(" ")
            try:
                changed, problems = apply(program, [{"edit": word, "at": at}])
                if problems:
                    continue
                # The cheap questions first: most changes are noticed by the program's own tests, or make no difference.
                app = compile_program(changed)[0]
                if any(run_scenario(app, test) for test in json.loads(base["files"].get("tests.json", "[]"))):
                    continue
                hidden = bench.tasks()[base["task"]]
                quick = oracle.judge(compile_program(changed)[0], replace(hidden, rules={}))
                if quick["correct"] and rng.random() < 0.7:  # perhaps only the exploration notices; that takes seconds
                    continue
                verdict = quick if not quick["correct"] else oracle.judge(compile_program(changed)[0], hidden)
                if verdict["correct"] or not check_app(app, Path(tmp))[0]:
                    continue
            except Exception:  # noqa: BLE001 - not a program
                continue
            found += 1
            yield {**base, "id": f"planted-{seed}-{found}", "wrong": True, "planted": True, "complaint": complaint(verdict), "line": f"{edit}   # was: {line}",
                   "files": {"program.json": json.dumps(changed), "tests.json": base["files"].get("tests.json", "[]"), "explore.json": base["files"].get("explore.json", "{}")}}  # fmt: skip


if __name__ == "__main__":
    work = agents() if sys.argv[1] == "agents" else planted(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
    with open(FILE if sys.argv[1] == "agents" else HERE / f"planted-{sys.argv[2]}.jsonl", "w") as out:
        for item in work:
            print(json.dumps(item), file=out, flush=True)

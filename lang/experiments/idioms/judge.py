"""Judge one task directory: python judge.py ARCH TASK DIRECTORY. Prints JSON."""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [os.environ.get("IFL_LANG", str(HERE / "rt")), str(HERE)]
from ifl.values import encode  # noqa: E402
from ifl.world import Script, run_call, run_scenario  # noqa: E402
from tasks import TASKS  # noqa: E402


def load(arch: str, where: Path):
    if arch == "ifl":
        from ifl.host import compile_program
        from ifl.project import Project

        return compile_program(Project(where).head())[0]
    from arena.python import host

    sys.modules["host"] = host
    return host.load(where)


def judge(arch: str, name: str, where: Path) -> dict:
    task, out = TASKS[name], {"task": name, "failed": []}
    out["draft_left"] = (where / "draft.json").exists()
    try:
        app = load(arch, where)
    except Exception as exc:  # noqa: BLE001
        return {**out, "correct": False, "failed": [f"does not load: {type(exc).__name__}: {exc}"[:300]]}
    app.invariants, app.flows = {}, {}
    for scenario in task.new + task.kept:
        if problem := run_scenario(app, scenario):
            out["failed"].append(f"{scenario['name']}: {problem}"[:300])
    for fn, args, good in task.laws:
        try:
            params = app.functions[fn][0]
            got = encode(run_call(app, app.empty_state(), fn, {k: app.schema.decode(params[k], v) for k, v in args.items()}, Script([])))
        except BaseException as exc:  # noqa: BLE001 - a hole counts as undecided, which is reported
            got = f"{type(exc).__name__}: {exc}"
        if not good(got):
            out["failed"].append(f"{fn}({args}) gives {got}"[:300])
            break
    return {**out, "correct": not out["failed"]}


if __name__ == "__main__":
    print(json.dumps(judge(sys.argv[1], sys.argv[2], Path(sys.argv[3]))))

"""Judge one task directory: python judge.py ifl|python TASK open|settled DIRECTORY. Prints JSON."""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [os.environ.get("IFL_LANG", str(HERE.parents[1])), str(HERE)]
import tasks  # noqa: E402
from ifl.values import encode  # noqa: E402
from ifl.world import Fail, Script, Undecided, run_call  # noqa: E402


class Session:
    def __init__(self, app) -> None:
        self.app, self.state = app, app.empty_state()

    def __call__(self, name: str, /, **args):
        entry = self.app.operations.get(name) or self.app.functions.get(name)
        if not entry:
            raise tasks.Broken(f"there is no {name}")
        params = entry[0]
        tasks.need(set(params) == set(args), f"{name} takes {', '.join(params) or 'nothing'}")
        given = {k: self.app.schema.decode(params[k], v) for k, v in args.items()}
        try:
            return encode(run_call(self.app, self.state, name, given, Script([])))
        except Fail as exc:
            return f"fails {exc.code}"
        except Undecided as exc:
            raise tasks.Undecided(exc.name) from None

    def rows(self, table: str) -> dict:
        return {i: encode(r) for i, r in self.state["t"][table].items()}


def load(lang: str, where: Path):
    if lang == "ifl":
        from ifl.host import compile_program
        from ifl.project import Project

        return compile_program(Project(where).head())[0]
    from arena.python import host

    sys.modules["host"] = host
    return host.load(where)


def judge(lang: str, name: str, settled: bool, where: Path) -> dict:
    task = next(t for t in tasks.TASKS if t.name == name)
    out = {"task": name, "settled": settled, "correct": True, "open": False, "choice": None, "problem": None, "draft_left": (where / "draft.json").exists()}
    try:
        app = load(lang, where)
        app.invariants, app.flows = {}, {}
        out["choice"] = task.check(lambda: Session(app), settled)
    except tasks.Undecided as exc:
        out |= {"open": True, "choice": f"?{exc}", "correct": not settled}
    except Exception as exc:  # noqa: BLE001 - whatever is wrong with the program is the finding
        out |= {"correct": False, "problem": f"{type(exc).__name__}: {exc}"[:300]}
    return out


if __name__ == "__main__":
    print(json.dumps(judge(sys.argv[1], sys.argv[2], sys.argv[3] == "settled", Path(sys.argv[4]))))

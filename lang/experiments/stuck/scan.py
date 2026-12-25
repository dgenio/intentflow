"""Does the check of stuck rows find programs with a dead end, and only those? Explores recorded programs of earlier experiments.

    python scan.py [PROCESSES]        writes results.jsonl; about ten minutes on two processors

Each program is explored twice from what its agent would have seen (its own explore.json) and from the starting state of the hidden judge.
"""
import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent / "maintenance")]


def programs():
    """(experiment, run, architecture, task, correct, files)"""
    old = HERE.parent / "maintenance/runs"
    for r in map(json.loads, (old / "results.jsonl").read_text().splitlines()):
        folder = old / r["run"]
        if folder.is_dir() and r["task"] != "answer":
            files = {p.name: p.read_text() for p in folder.iterdir()}
            if r["arm"] != "python-tests":  # that arm had no explorer
                files.setdefault("explore.json", "{}")
            yield "maintenance", r["run"], r["arm"].split("-")[0], r["task"], r["correct"], files
    new = HERE.parent / "tournament/runs"
    verdicts = {r["run"]: r for r in map(json.loads, (new / "results.jsonl").read_text().splitlines())}
    for p in map(json.loads, (new / "programs.jsonl").read_text().splitlines()):
        r = verdicts[p["run"]]
        yield "tournament", r["run"], r["arm"].split("-")[0], r["task"], r["correct"], p["files"]


def one(item):
    import bench
    from ifl.world import Bounds, explore

    experiment, run, arch, task, correct, files = item
    out = {"experiment": experiment, "run": run, "language": arch, "task": task, "correct": correct}
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            Path(tmp, name).write_text(text)
        hidden = bench.tasks()[task].explore
        if not hidden:
            return None
        try:
            app = bench.loader(arch)(tmp)
        except Exception as exc:  # noqa: BLE001
            return {**out, "error": f"does not load: {exc}"[:200]}
        if not all(isinstance(key, tuple) for key in app.flows):
            return {**out, "error": "its flow has a wrong shape and is not enforced"}
        for name, config in (("own", json.loads(files.get("explore.json", "null"))), ("judge", hidden)):
            if config is None:
                continue
            report = explore(app, config.get("seed", []), config.get("samples", {}), Bounds(**config.get("bounds", {})), invariants=set(), progress=True)
            out[name] = {"states": report.states, "violation": f"{report.violation}: {report.detail}" if report.violation else None, "trace": report.trace}
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 2) as pool, open(HERE / "results.jsonl", "w") as file:
        for result in pool.map(one, list(programs())):
            if result:
                print(json.dumps(result), file=file, flush=True)

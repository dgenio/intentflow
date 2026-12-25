"""Final programs of runs, packed one run to a line, and judged again.

    python runs.py pack EXPERIMENT RUNS_DIRECTORY PREFIX     write EXPERIMENT/runs/programs.jsonl
    python runs.py rejudge EXPERIMENT [RUN...]               unpack, judge, compare with EXPERIMENT/runs/results.jsonl

EXPERIMENT is idioms, handoff, unsettled or tournament. The transcripts of the agents are not published: they hold the instructions of the tool that
ran them.
"""
import json, os, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEEP = {"program.json", "draft.json", "notes.json", "app.py", "invariants.py", "tests.json", "explore.json", "NOTES.md", "HANDOFF.md", "library.ifl", "library.py", "program.ifl", "program.rules", "program.cells", "program.goals", "found.json"}


def pack(experiment: str, runs: str, prefix: str) -> None:
    lines = []
    for run in sorted(Path(runs).glob(f"{prefix}*")):
        files = {str(p.relative_to(run)): p.read_text() for p in sorted(run.rglob("*")) if p.name in KEEP and not p.is_symlink() and "tmp" not in p.parts[len(run.parts):] and "history" not in p.parts[len(run.parts):]}
        lines.append(json.dumps({"run": run.name, "files": files}))
    (HERE / experiment / "runs/programs.jsonl").write_text("\n".join(lines) + "\n")


def judge(experiment: str, run: str, files: dict[str, str], before: dict) -> bool | dict:
    env = {**os.environ, "IFL_LANG": str(HERE.parent)}
    lang = run.split("-")[experiment != "unsettled"]
    ask = lambda name, where: json.loads(subprocess.run([sys.executable, "judge.py", lang, name, str(where)], cwd=HERE / experiment, env=env, capture_output=True, text=True, check=True).stdout)["correct"]  # noqa: E731
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            path = Path(tmp, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        if experiment == "tournament":
            work = Path(tmp, "runs", run)
            work.mkdir(parents=True)
            for name in files:
                Path(tmp, name).rename(work / name)
            work.with_name(f"{run}.json").write_text(json.dumps({"run": run, "arm": before["arm"], "task": before["task"]}))
            got = subprocess.run([sys.executable, "bench.py", "judge", run], cwd=HERE / "maintenance", env={**env, "IFL_RUNS": str(work.parent)}, capture_output=True, text=True, check=True)
            return json.loads(got.stdout)["correct"]
        if experiment == "unsettled":
            out = {}
            for t in before["tasks"]:
                got = subprocess.run([sys.executable, "judge.py", lang, t["task"], "settled" if t["settled"] else "open", f"{tmp}/{t['place']}-{t['task']}"], cwd=HERE / experiment, env=env, capture_output=True, text=True, check=True)
                out[t["task"]] = {k: json.loads(got.stdout)[k] for k in ("correct", "open", "choice")}
            return out
        if experiment == "handoff":
            return ask(run.split("-")[3], tmp)
        for d in (d for d in Path(tmp).iterdir() if d.name[0].isdigit()):
            for lib in Path(tmp, "shared").glob("library.*"):
                (d / lib.name).symlink_to(lib)
        return {d.name.split("-", 1)[1]: ask(d.name.split("-", 1)[1], d) for d in sorted(Path(tmp).iterdir()) if d.name[0].isdigit()}


def verdict(experiment: str, result: dict) -> bool | dict:
    if experiment in ("handoff", "tournament"):
        return result["correct"]
    if experiment == "unsettled":
        return {t["task"]: {k: t[k] for k in ("correct", "open", "choice")} for t in result["tasks"]}
    return {t: x["correct"] for t, x in result["tasks"].items()}


def rejudge(experiment: str, names: list[str]) -> int:
    read = lambda f: {r["run"]: r for r in map(json.loads, (HERE / experiment / "runs" / f).read_text().splitlines())}  # noqa: E731
    programs, before = read("programs.jsonl"), read("results.jsonl")
    names = names or sorted(programs)
    with ThreadPoolExecutor(4) as pool:
        verdicts = list(pool.map(lambda n: judge(experiment, n, programs[n]["files"], before[n]), names))
    old = [verdict(experiment, before[n]) for n in names]
    different = [(n, a, b) for n, a, b in zip(names, old, verdicts) if a != b]
    for d in different:
        print("different", *d)
    print(f"{len(names) - len(different)} of {len(names)} runs judged as before")
    return bool(different)


if __name__ == "__main__":
    command, experiment, *rest = sys.argv[1:]
    sys.exit(pack(experiment, *rest) if command == "pack" else rejudge(experiment, rest))

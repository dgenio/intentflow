"""Final programs of runs, packed one run to a line, and judged again.

    python runs.py pack EXPERIMENT RUNS_DIRECTORY PREFIX     write EXPERIMENT/runs/programs.jsonl
    python runs.py rejudge EXPERIMENT [RUN...]               unpack, judge, compare with EXPERIMENT/runs/results.jsonl

EXPERIMENT is idioms or handoff. The transcripts of the agents are not published: they hold the instructions of the tool that
ran them.
"""
import json, os, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEEP = {"program.json", "draft.json", "notes.json", "app.py", "invariants.py", "tests.json", "explore.json", "NOTES.md", "HANDOFF.md", "library.ifl", "library.py"}


def pack(experiment: str, runs: str, prefix: str) -> None:
    lines = []
    for run in sorted(Path(runs).glob(f"{prefix}*")):
        files = {str(p.relative_to(run)): p.read_text() for p in sorted(run.rglob("*")) if p.name in KEEP and not p.is_symlink() and "tmp" not in p.parts[len(run.parts):] and "history" not in p.parts[len(run.parts):]}
        lines.append(json.dumps({"run": run.name, "files": files}))
    (HERE / experiment / "runs/programs.jsonl").write_text("\n".join(lines) + "\n")


def judge(experiment: str, run: str, files: dict[str, str]) -> bool | dict:
    env = {**os.environ, "IFL_LANG": str(HERE.parent)}
    lang = run.split("-")[1]
    ask = lambda name, where: json.loads(subprocess.run([sys.executable, "judge.py", lang, name, str(where)], cwd=HERE / experiment, env=env, capture_output=True, text=True, check=True).stdout)["correct"]  # noqa: E731
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            path = Path(tmp, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        if experiment == "handoff":
            return ask(run.split("-")[3], tmp)
        for d in (d for d in Path(tmp).iterdir() if d.name[0].isdigit()):
            for lib in Path(tmp, "shared").glob("library.*"):
                (d / lib.name).symlink_to(lib)
        return {d.name.split("-", 1)[1]: ask(d.name.split("-", 1)[1], d) for d in sorted(Path(tmp).iterdir()) if d.name[0].isdigit()}


def rejudge(experiment: str, names: list[str]) -> int:
    read = lambda f: {r["run"]: r for r in map(json.loads, (HERE / experiment / "runs" / f).read_text().splitlines())}  # noqa: E731
    programs, before = read("programs.jsonl"), read("results.jsonl")
    names = names or sorted(programs)
    with ThreadPoolExecutor(4) as pool:
        verdicts = list(pool.map(lambda n: judge(experiment, n, programs[n]["files"]), names))
    old = [before[n]["correct"] if experiment == "handoff" else {t: x["correct"] for t, x in before[n]["tasks"].items()} for n in names]
    different = [(n, a, b) for n, a, b in zip(names, old, verdicts) if a != b]
    for d in different:
        print("different", *d)
    print(f"{len(names) - len(different)} of {len(names)} runs judged as before")
    return bool(different)


if __name__ == "__main__":
    command, experiment, *rest = sys.argv[1:]
    sys.exit(pack(experiment, *rest) if command == "pack" else rejudge(experiment, rest))

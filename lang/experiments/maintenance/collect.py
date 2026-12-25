"""Judge runs and join them with what they cost, from the transcripts of the agents in $TRANSCRIPTS.

The transcripts are not published: they hold the instructions of the tool that ran the agents. """
import json, os, re, subprocess, sys
from pathlib import Path
from usage import usage
TIERS = json.loads(os.environ["TIERS"])  # part of a model name -> "smaller" or "larger"
RUNS = Path(os.environ["IFL_RUNS"]); ROOT = Path(os.environ["TRANSCRIPTS"])
def transcripts():
    out = {}
    for p in ROOT.rglob("agent-*.jsonl"):
        m = re.search(r"(?:You maintain a small program\. Work only inside |Your job is described in )\S*?/runs/([\w-]+)", p.read_text())
        if m: out[m[1]] = p
    return out
def rows(names):
    T = transcripts(); names = [n for n in names if n in T]; out = []
    from concurrent.futures import ThreadPoolExecutor
    def judge(part): return subprocess.run([sys.executable, "bench.py", "judge", *part], capture_output=True, text=True).stdout.splitlines()
    with ThreadPoolExecutor(3) as pool:
        for lines in pool.map(judge, [names[i:i+4] for i in range(0, len(names), 4)]): out += lines
    assert len(out) == len(names), (len(out), names)
    for name, line in zip(names, out):
        r = json.loads(line); u = usage(T[name]); model = re.search(r'"modelId": ?"([^"]+)', T[name].read_text())[1]
        r["tier"] = TIERS[model.split("-")[1]]
        outside = [c for n, c in u["calls"] if n != "SubagentHandback" and re.search(r"intentflow-lang|arena_private|/frozen/|/rt/|(research|runs_stray)/", c)]
        r.update({k: u[k] for k in ("turns", "tools", "output", "grown", "sec", "finished")}, outside=len(outside))
        yield r
if __name__ == "__main__":
    known = {}
    keep = RUNS / "results.jsonl"
    if keep.exists(): known = {r["run"]: r for r in map(json.loads, keep.read_text().splitlines())}
    names = [n for pat in sys.argv[1:] for n in sorted(p.stem for p in RUNS.glob(f"{pat}*.json"))]
    todo = [n for n in names if not known.get(n, {}).get("finished")]
    for r in rows(todo): known[r["run"]] = r
    keep.write_text("".join(json.dumps(known[k]) + "\n" for k in sorted(known)))
    for n in names:
        r = known.get(n)
        if not r: print(f"{n:30} not started"); continue
        why = r.get("error") or "; ".join([*r.get("missing", []), *r.get("failed", []), *r.get("regressions", []), (r.get("violation") or "").replace("\n", " | ")])
        print(f"{n:30} {'OK ' if r['correct'] else 'BAD' if r['finished'] else '...'} turns={r['turns']:2} tools={r['tools']:2} out={r['output']:6} grown={r['grown']:6} sec={r['sec']:4} outside={r['outside']} {why[:300]}")

import json, collections, sys
from pathlib import Path
E = Path(__file__).resolve().parents[2]/"experiments"
sys.path.insert(0, str(E/"maintenance"))
import analyse
read=lambda n:[json.loads(l) for l in (E/n/"runs/results.jsonl").read_text().splitlines()]
# maintenance, held-out only
R=[r for r in read("maintenance") if r["set"]=="held-out"]
tmp=Path(__file__).parent/"tmp/heldout.jsonl"; tmp.parent.mkdir(exist_ok=True); tmp.write_text("\n".join(map(json.dumps,R))+"\n")
analyse.DATA=tmp; analyse.main([])
print("outside:", sum(r["outside"] for r in R), "commands in", sum(bool(r["outside"]) for r in R), "runs of 98;", {r["run"]:r["outside"] for r in read("maintenance") if r["outside"]})
print("\n== idioms"); R=read("idioms"); print(len(R), R[0].keys()); print(json.dumps({k:(v if k!='tasks' else {t:{a:b for a,b in x.items()} for t,x in v.items()}) for k,v in R[0].items()})[:2500])
print("\n== handoff"); R=read("handoff"); print(len(R), R[0].keys()); 
for r in R: print(r["run"], r["correct"], r["output"], r.get("limit"), r.get("holes"), r.get("draft_left"))

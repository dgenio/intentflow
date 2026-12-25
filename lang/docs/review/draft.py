import sys; sys.argv=['x']
from stricter import *
from ifl.host import compile_program
d=E/"runs/h2-ifl-edit-again"
for f in ("program.json","draft.json"):
    app=compile_program({k:v for k,v in json.loads((d/f).read_text()).items()})[0]
    r=oracle.judge(app,T["again"]); print(f, r["correct"], r["failed"][:2], r["regressions"][:2], (r["violation"] or "")[:200])
    app=compile_program(json.loads((d/f).read_text()))[0]; app.flows={}; app.invariants={}
    print("   stricter:", [s["name"] for s in MORE["again"] if oracle.run_scenario(app,s,check=True)])
print(bench.published()["h2-ifl-edit-again"]["report"])

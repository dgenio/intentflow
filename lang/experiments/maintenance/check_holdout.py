"""Untouched programs must fail `new`; reference solutions must pass everything, their own rules too."""
import shutil, subprocess, sys, tempfile, json, re
from pathlib import Path
R = str(Path(__file__).resolve().parents[2])
sys.path[:0] = [R, str(Path(__file__).parent)]
import bench, oracle, refs
def main(arch, name):
    task = bench.tasks()[name]
    for solved in (False, True):
        if solved and name not in refs.REFS and name not in ("rename", "tickets"): continue
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(bench.base_dir(arch, task.domain), d, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "history"))
            for f, a, b in task.plant.get(arch, []) + (refs.REFS.get(name, {}).get(arch, []) if solved else []):
                s = (Path(d) / f).read_text(); assert s.count(a) == 1, (arch, name, s.count(a), a); (Path(d) / f).write_text(s.replace(a, b))
            if solved and name == "rename":
                f = Path(d) / ("app.py" if arch == "python" else "program.ifl"); s = f.read_text()
                if arch == "python":
                    s = s.replace('"product": "ref Product", "qty": "int"},\n    # Goods', '"product": "ref Product", "units": "int"},\n    # Goods').replace("line.qty", "line.units").replace("existing.qty", "existing.units").replace("product=product, qty=qty)\n\n\ndef confirm", "product=product, units=qty)\n\n\ndef confirm")
                    i = Path(d) / "invariants.py"; i.write_text(i.read_text().replace("line.qty", "line.units"))
                else:
                    s = s.replace("  product: ref Product\n  qty: int\n}\n\n# Goods", "  product: ref Product\n  units: int\n}\n\n# Goods").replace("l.qty", "l.units").replace("product: product, qty: qty }\n      return l", "product: product, units: qty }\n      return l")
                f.write_text(s)
            if solved and name == "tickets":
                f = "app.py" if arch == "python" else "program.ifl"; shutil.copy(Path(__file__).parent / f"tickets_ref/{f}", Path(d) / f)
            r = oracle.judge(bench.loader(arch)(d), task)
            print(f"{name:9} {arch:7} {'ref ' if solved else 'base'}", "OK" if r["correct"] else f"missing {r['missing']} failed {len(r['failed'])}/{len(task.new)} regressions {len(r['regressions'])} violation {str(r['violation'])[:300]!r}", *(r["failed"] + r["regressions"] if solved else []), sep="  ")
            if solved:
                tool = [sys.executable, "-m", "ifl" if arch == "ifl" else "arena.python.cli", "-C", d, "check"]
                p = subprocess.run(tool, capture_output=True, text=True, env={"PYTHONPATH": R, "PATH": "/usr/bin:/usr/local/bin"})
                print("   own check:", " | ".join((p.stdout + p.stderr).strip().splitlines()[-3:])[:400])
if len(sys.argv) > 1: main(*sys.argv[1:])
else:
    jobs = [subprocess.Popen([sys.executable, __file__, a, n], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for n in ("returns", "overbook", "prices", "rename", "again", "mixed", "tickets") for a in ("ifl", "python")]
    for j in jobs: print(j.communicate()[0].strip())

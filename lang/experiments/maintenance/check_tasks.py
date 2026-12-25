"""The untouched base program must pass `kept`, fail `new`, and break no rule."""
import copy, sys, tempfile, shutil
from pathlib import Path
R = str(Path(__file__).resolve().parents[2])
sys.path[:0] = [R, str(Path(__file__).parent)]
from arena.python import host
sys.modules["host"] = host
from ifl import parse_program, compile_program
import payments_tasks as T, oracle
loaders = {"python": (R + "/arena/python/payments", host.load), "ifl": (R + "/arena/payments", lambda d: compile_program(parse_program((Path(d) / "program.ifl").read_text()))[0])}
for task in T.TASKS:
    for arch, (base, load) in loaders.items():
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(base, d, dirs_exist_ok=True)
            for f, a, b in task.plant.get(arch, []):
                s = (Path(d) / f).read_text(); assert s.count(a) == 1, (arch, a); (Path(d) / f).write_text(s.replace(a, b))
            r = oracle.judge(load(d), task)
            print(task.name, arch, "missing", r["missing"], "new failed", len(r["failed"]), "/", len(task.new), "regressions", r["regressions"], "violation", r["violation"])

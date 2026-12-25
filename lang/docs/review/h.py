"""Small helpers for the reproductions. Runs against the lang/ that contains it."""
import sys, os, json, tempfile, traceback, pathlib
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
(HERE / "tmp").mkdir(exist_ok=True)
sys.path.insert(0, str(HERE.parents[1]))
sys.setrecursionlimit(1000)
from ifl.syntax import *
from ifl.syntax import parse_program, print_program, strip
from ifl.host import compile_program, ProgramError
from ifl.interp import interpreted
from ifl.project import Project
from ifl.world import run_call, Script, Fail, Undecided, Violation, explain
from ifl.values import encode
from ifl.__main__ import build, guarded

def project(text, explore=None, tests=None, **files):
    d = pathlib.Path(tempfile.mkdtemp(dir=HERE / "tmp"))
    p = parse_program(text)
    (d / "program.json").write_text(json.dumps(p, indent=1))
    if explore is not None: (d / "explore.json").write_text(json.dumps(explore))
    if tests is not None: (d / "tests.json").write_text(json.dumps(tests))
    for k, v in files.items(): (d / k.replace("__", ".")).write_text(v)
    return d

def cli(d, *argv, stdin=""):
    """What `python3 -m ifl -C d argv` does, without a new process."""
    print(f"$ ifl {' '.join(argv)}" + (f" <<EOF\n{stdin.rstrip()}\nEOF" if stdin else ""))
    try:
        ok, text = guarded(build().parse_args(["-C", str(d), *argv]), stdin)
        print(text, f"\n[exit {0 if ok else 1}]")
        return ok, text
    except BaseException as e:
        print("PYTHON TRACEBACK:", "".join(traceback.format_exception_only(e)).strip()[:600])
        return None, repr(e)

def both(text, name, **args):
    out = []
    for make in (lambda p: compile_program(p)[0], interpreted):
        p = parse_program(text)
        try:
            app = make(p)
            params = (app.functions.get(name) or app.operations.get(name))[0]
            a = {k: app.schema.decode(params[k], v) for k, v in args.items()}
            out.append(("value", encode(run_call(app, app.empty_state(), name, a, Script([])))))
        except Fail as e: out.append(("fail", e.code))
        except Exception as e: out.append(("error", type(e).__name__ + ": " + str(e)[:150]))
        except (Undecided, Violation) as e: out.append((type(e).__name__, str(e)))
    return out

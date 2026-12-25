"""How good are checks? Used by the agents that write them, on the training programs, and by us, on programs that they never saw.

    python score.py [CHECK...]         tries checks/NAME.py (default: all) on every program in programs/
"""

import importlib.util
import json
import pickle
import sys
import time
from pathlib import Path

ROOT = Path.cwd()
sys.path.insert(0, str(Path(__file__).resolve().parent))


def load(name: str, programs: Path = ROOT / "programs"):
    """(graph of the changed program, graph of the program before the change or None)"""
    return pickle.loads((programs / f"{name}.graph").read_bytes())


def checks(names: list[str], place: Path = ROOT / "checks") -> dict:
    found = {}
    for path in sorted(place.glob("*.py")):
        if not names or path.stem in names:
            spec = importlib.util.spec_from_file_location(path.stem, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            found[path.stem] = module.check
    return found


def score(tried: dict, programs: Path = ROOT / "programs") -> dict:
    index = json.loads((programs / "index.json").read_text())
    out = {name: {"caught": {}, "false": {}, "errors": {}, "seconds": 0.0} for name in tried}
    for name, about in index.items():
        new, old = load(name, programs)
        for check, call in tried.items():
            begun = time.time()
            try:
                said = [str(x) for x in call(new, old)]
            except Exception as exc:  # noqa: BLE001
                out[check]["errors"][name] = f"{type(exc).__name__}: {exc}"
                said = []
            out[check]["seconds"] += time.time() - begun
            if said:
                out[check]["caught" if about["wrong"] else "false"][name] = said[0]
    return out


if __name__ == "__main__":
    index = json.loads((ROOT / "programs/index.json").read_text())
    wrong = [n for n, a in index.items() if a["wrong"]]
    results = score(checks(sys.argv[1:]))
    for name, r in results.items():
        print(f"{name}: catches {len(r['caught'])} of {len(wrong)} wrong programs, false alarms on {len(r['false'])} of {len(index) - len(wrong)} right ones, {r['seconds']:.0f} s")
        for kind in ("caught", "false", "errors"):
            for program, said in list(r[kind].items())[:60 if kind == "caught" else 8]:
                print(f"   {kind} {program}: {said[:160]}")
    print("\ncaught by none of these:", ", ".join(n for n in wrong if not any(n in r["caught"] for r in results.values())))

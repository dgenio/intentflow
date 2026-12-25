"""Reference solutions for both languages, and wrong ones that the judge must refuse."""
import json, os, re, shutil, sys
from pathlib import Path
E2 = Path(__file__).parents[1]; sys.path[:0] = [os.environ.get("IFL_LANG", str(E2 / "dev/lang")), str(E2)]
from ifl.project import Project; from ifl.syntax import parse_program
from judge import judge; from tasks import TASKS, VISIBLE
LOG = {"gym": "Booking", "wallet": "Transfer", "clinic": "Visit", "depot": "Parcel"}
SPLIT_IFL = "add\n  fn split_bill(total: int, names: [text]) -> {text: int} {\n    let extra = slice([n for n in names by n], 0, total % len(names))\n    return {n: total / len(names) + (if n in extra then 1 else 0) for n in names}\n  }\n"
SPLIT_PY = '\n\ndef split_bill(db, total: "int", names: "[text]"):\n    extra = sorted(names)[: total % len(names)]\n    return {n: total // len(names) + (n in extra) for n in names}\n\n\nFUNCTIONS.append(split_bill)\n'
def edits(name, wrong=False):
    d = TASKS[name].domain; hist = f"apply history(owner: {LOG[d]}, field: status, log: {LOG[d]}Log)\n"
    once = lambda op, key='""': f"apply once(op: {op}, key: {key})\n"
    return {"gym-history": hist, "gym-repeat": once("top_up") + once("book"), "wallet-repeat": once("send") + once("deposit"), "wallet-history": hist,
        "clinic-history": hist, "clinic-repeat": once("arrange") + once("pay"), "depot-both": hist + once("store") + once("clear_shelf"),
        "depot-which": once("tip") + (once("announce") if wrong else ""), "clinic-each": once("arrange", '""' if wrong else "patient") + once("pay", "patient"), "clinic-split": SPLIT_IFL}[name]
def python(name, src, wrong=False):
    d = TASKS[name].domain; table = LOG[d]
    def hist(s):
        s = re.sub(r"^(\s*)([\w.]+)\.status = (.*)$", rf'\1change(db, \2, "status", \3, "{table}Log")', s, flags=re.M)
        return s.replace("TABLES = {\n", f'TABLES = {{\n    "{table}Log": {{"{table.lower()}": "ref {table}", "old": "{table}Status", "new": "{table}Status"}},\n')
    def once(s, *ops, key=None):
        s = s.replace("TABLES = {\n", 'TABLES = {\n    "Asked": MEMO,\n')
        for op in ops: s = s.replace(f"def {op}(", f'@once("Asked", {key!r})\ndef {op}(')
        return s
    s = src.replace("from host import Fail\n", "from host import Fail\nfrom library import MEMO, change, once\n")
    return {"gym-history": lambda: hist(s), "gym-repeat": lambda: once(s, "top_up", "book"), "wallet-repeat": lambda: once(s, "send", "deposit"), "wallet-history": lambda: hist(s),
        "clinic-history": lambda: hist(s), "clinic-repeat": lambda: once(s, "arrange", "pay"), "depot-both": lambda: once(hist(s), "store", "clear_shelf"),
        "depot-which": lambda: once(s, "tip", *(["announce"] if wrong else [])), "clinic-each": lambda: once(s, "arrange", "pay", key=None if wrong else "patient"), "clinic-split": lambda: s + SPLIT_PY}[name]()
if __name__ == "__main__":
    out = E2 / "refs/out"; shutil.rmtree(out, ignore_errors=True)
    for wrong in (False, True):
        for name, task in TASKS.items():
            if wrong and name not in ("depot-which", "clinic-each"): continue
            i, p = out / f"{name}-ifl{'-wrong' * wrong}", out / f"{name}-py{'-wrong' * wrong}"; i.mkdir(parents=True); p.mkdir()
            (i / "program.json").write_text(json.dumps(parse_program((E2 / f"programs/{task.domain}.ifl").read_text()))); shutil.copy(E2 / "refs/library.ifl", i)
            ok, text = Project(i).edit(edits(name, wrong))
            if not ok: print(name, text)
            shutil.copy(E2 / "refs/library.py", p); (p / "app.py").write_text(python(name, (E2 / f"programs/{task.domain}.py").read_text(), wrong))
            for arch, where in (("ifl", i), ("python", p)):
                r = judge(arch, name, where); print(name, arch, "WRONG" if wrong else "", r["correct"], *r["failed"][:1])

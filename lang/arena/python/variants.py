"""The questions of `ifl/unsettled.py` for a Python program: what does a change decide that no rule decides?

The program before the task is `.before`, if it is there. A question is asked once for each version of a function.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import Any, Iterator

from ifl.unsettled import WRAPS, Variant, questions
from ifl.world import App

from . import host

FLIP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt}
SIGN = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}
ASK = 'Does the task settle these? For each one that it does not, say so in your report, or leave it open with undecided("...").'


def functions(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    return {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}


def text(node: ast.AST) -> str:
    return ast.unparse(node)


def rewrites(fn: ast.FunctionDef, known: set[str]) -> Iterator[tuple[str, int, str, str]]:
    """The function with one place changed: what, how likely it is to be open, and its new source."""
    for stmt in (s for s in ast.walk(fn) if isinstance(s, ast.stmt) and s is not fn):
        heads = [v for f, v in ast.iter_fields(stmt) if isinstance(v, ast.expr)]
        for node in (n for head in heads if text(head) not in known for n in ast.walk(head)):
            place = f"{fn.name}, line {node.lineno}" if hasattr(node, "lineno") else fn.name
            if isinstance(node, ast.Constant) and type(node.value) is int and node.value >= 2:
                node.value += 1
                yield f"With {node.value} for {node.value - 1}", 2, text(fn), place
                node.value -= 1
            elif isinstance(node, ast.Compare) and type(node.ops[0]) in FLIP and not any(isinstance(n, ast.Constant) and n.value == 0 for n in (node.left, *node.comparators)):
                was, shown = node.ops[0], text(node)
                node.ops[0] = FLIP[type(was)]()
                yield f"With `{SIGN[type(node.ops[0])]}` in `{shown}`", 3, text(fn), place
                node.ops[0] = was
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.FloorDiv):
                shown, left, right = text(node), node.left, node.right
                # -(-a // b), written as a subtraction so that the node can stay what it is
                node.op, node.left, node.right = ast.Sub(), ast.Constant(0), ast.BinOp(ast.UnaryOp(ast.USub(), left), ast.FloorDiv(), right)
                yield f"If `{shown}` is rounded up", 1, text(fn), place
                node.op, node.left, node.right = ast.FloorDiv(), left, right


def variants(root: Path, source: str, base: ast.Module, names: list[str], app: App) -> Iterator[Variant]:
    lines, now = source.splitlines(), functions(ast.parse(source))
    before = functions(base)
    for name in names:
        for what, rank, wrap in WRAPS if name in app.functions else WRAPS[:1]:
            other = host.load(root)
            kind = other.functions if name in other.functions else other.operations
            kind[name] = (kind[name][0], wrap(kind[name][1]))
            yield Variant(name, what, rank, other)
        known = {text(n) for n in ast.walk(before[name]) if isinstance(n, ast.expr)} if name in before else set()
        first = min([now[name].lineno, *(d.lineno for d in now[name].decorator_list)])
        for what, rank, new, place in rewrites(now[name], known):
            changed = "\n".join([*lines[: first - 1], new, *lines[now[name].end_lineno :]])
            yield Variant(name, what, rank, host.load(root, changed), place)


def unsettled(root: Path) -> str:
    path, asked = root / ".before", root / ".asked.json"
    if not path.exists():
        return ""
    source, base = (root / "app.py").read_text(), ast.parse(path.read_text())
    old, now = functions(base), functions(ast.parse(source))
    done: dict[str, str] = json.loads(asked.read_text()) if asked.exists() else {}
    mark = {n: hashlib.sha256(ast.dump(f).encode()).hexdigest()[:12] for n, f in now.items()}
    app = host.load(root)
    names = [n for n, f in now.items() if (n in app.functions or n in app.operations) and done.get(n) != mark[n] and (n not in old or ast.dump(old[n]) != ast.dump(f))]
    if not names:
        return ""
    asked.write_text(json.dumps({**done, **{n: mark[n] for n in names}}))
    config: dict[str, Any] = json.loads((root / "explore.json").read_text()) if (root / "explore.json").exists() else {}
    found = questions(app, variants(root, source, base, names, app), lambda _: [], config)
    return "\n".join(["", "decided in this change, and by no rule:", *(f"  {line}" for line in found), ASK]) if found else ""

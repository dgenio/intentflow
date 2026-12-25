"""Programs that change programs.

An idiom is an operation in `library.ifl`. Its tables are not data but the
program it is applied to: every declaration, its parts, its statements, and what
each routine touches. It asks questions with ordinary queries, refuses with
`require ... else code`, and changes the program by emitting edits, which then
go through the same type check, tests, rules and commit as edits written by
hand. Nothing here knows any particular idiom.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .check import Compiler
from .host import compile_program
from .interp import Interpreter
from .syntax import (
    KINDS,
    Program,
    blocks,
    parse_expr,
    parse_program,
    print_declaration,
    print_statement,
    signature,
    strip,
)
from .values import parse_type
from .world import Fail, Script, Violation, run_call

PRELUDE = """\
# One declaration. kind: enum, record, table, effect, fn, operation, invariant, law
table Decl { name: text, kind: text, returns: text, internal: bool, code: text }
# A field of a table or record, a parameter, a variant of an enum, an outcome of an effect
table Part { of: ref Decl, name: text, type: text, default: text }
# An allowed change of a field with `flow`
table Flow { of: ref Decl, field: text, old: text, new: text }
# One statement. does: let, var, assign, set, insert, call, require, if, for, while, match, perform, return, fail
# target: the variable, field, table, operation or effect; value: its expression; inside, branch: the statement around it
table Step {
  of: ref Decl
  id: text
  does: text
  line: text
  target: text
  value: text
  args: {text: text}
  inside: text
  branch: text
}
# What a routine can do, also through what it calls. how: reads, writes, performs, fails, calls
table Touch { of: ref Decl, how: text, what: text }
# What the idiom changes: filled in by `emit`
table Edit { head: text, code: text }
"""

_KIND = dict(zip(KINDS, ("enum", "record", "table", "effect", "fn", "operation", "invariant", "law")))
_TARGET = {"set": "field", "insert": "table", "call": "op", "perform": "effect", "fail": "code", "require": "else"}
_VALUE = ("value", "cond", "source")


class Library:
    """The idioms of a project, compiled."""

    def __init__(self, text: str) -> None:
        self.text = text
        mirror_, own = parse_program(PRELUDE), parse_program(text)
        self.program = {kind: {**own[kind], **mirror_[kind]} for kind in KINDS}
        self.app, self.compiled = compile_program(self.program)
        self.names = [n for n, d in self.program["operations"].items() if not d.get("internal")]

    def version(self, name: str) -> str:
        """Changes when the idiom, or anything it uses, does something else."""
        used = {name, *self.compiled.facts[name].calls}
        parts = {n: strip(d) for kind in KINDS for n, d in self.program[kind].items() if n in used}
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:8]

    def describe(self, name: str) -> str:
        decl = self.program["operations"][name]
        return f"{signature('operations', name, decl).removeprefix('operation ')}  # {decl.get('doc', 'no description')}"

    def expand(self, name: str, args: dict[str, str], target: Program) -> str:
        """The edits that this idiom makes to `target`, as text."""
        if name not in self.names:
            raise ValueError(f"no idiom {name!r}" + Compiler.hint(name, self.names))
        params = self.program["operations"][name]["params"]
        if set(args) != set(params):
            raise ValueError(f"idiom {name} takes {', '.join(f'{k}: {t}' for k, t in params.items()) or 'nothing'}")
        state, values = self.app.empty_state(), {}
        world = self.app.world(self.app, state, Script([]))
        run = Interpreter(self.program, self.compiled, self.app)
        for key, text in args.items():
            node, type_ = parse_expr(text), parse_type(params[key])
            if node[0] == "name":  # `op: ship` means the text "ship": idioms are mostly given names
                node = ("text", node[1]) if type_ == ("text",) else node
            values[key] = self.app.schema.decode(type_, _json(run.expr(world, node, {})))
        mirror(world, target)
        try:
            run_call(self.app, state, name, values, Script([]))
        except Fail as exc:
            raise ValueError(f"idiom {name} does not apply here: {exc.code}") from None
        except Violation as exc:
            raise ValueError(f"idiom {name} broke its own rule {exc.name} {exc.detail}") from None
        out = []
        for row in state["t"]["Edit"].values():
            out += [row["head"], *(f"  {line}" for line in row["code"].splitlines())]
        return "\n".join(out)


def _json(value: Any) -> Any:
    return [_json(v) for v in value] if isinstance(value, tuple) else value


def mirror(world: Any, p: Program) -> None:
    """Fill the tables of PRELUDE from a program."""
    facts = Compiler(p).facts
    for kind in KINDS:
        for name, decl in p[kind].items():
            code = print_declaration(kind, name, decl)
            row = world.insert("Decl", name=name, kind=_KIND[kind], returns=decl.get("returns", ""), internal=bool(decl.get("internal")), code=code)
            parts: dict[str, Any] = decl.get("params") or decl.get("fields") or decl.get("variants") or {}
            for part, spec in {**parts, **dict.fromkeys(decl.get("outcomes", ()), "outcome")}.items():
                spec = spec if isinstance(spec, dict) and "type" in spec else {"type": spec or ""}
                type_ = spec["type"] if isinstance(spec["type"], str) else ", ".join(f"{k}: {t}" for k, t in spec["type"].items())
                world.insert("Part", of=row, name=part, type=type_, default=spec.get("default", ""))
            for field, pairs in decl.get("flows", {}).items():
                for old, new in pairs:
                    world.insert("Flow", of=row, field=field, old=old, new=new)
            _steps(world, row, decl.get("body", []), "", "")
            f = facts.get(name)
            touched = {"reads": f.reads, "writes": f.writes - f.effects, "performs": f.effects, "fails": f.fails, "calls": f.calls} if f else {}
            for how, whats in touched.items():
                for what in sorted(whats):
                    world.insert("Touch", of=row, how=how, what=what)


def _steps(world: Any, of: str, body: list[dict[str, Any]], inside: str, branch: str) -> None:
    for s in body:
        world.insert(
            "Step",
            of=of,
            id=s["id"],
            does=s["do"],
            line=print_statement(s),
            target=s.get(_TARGET.get(s["do"], "name"), ""),
            value=next((s[k] for k in _VALUE if k in s), ""),
            args=world.app.schema.decode("{text: text}", s.get("args") or s.get("values") or {}),
            inside=inside,
            branch=branch,
        )
        for name, block in blocks(s).items():
            _steps(world, of, block, s["id"], name)


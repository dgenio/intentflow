"""Second backend: evaluates the graph directly, without generating Python.

It exists to check the first one: tests run both on the same programs and
inputs, so a mistake in either shows up as a disagreement."""

from __future__ import annotations

import operator
from typing import Any, Iterator

from .check import Compiler
from .host import compile_program
from .syntax import (
    Expr,
    Program,
    Stmt,
    holes_in,
    parse_expr,
    print_statement,
    print_statements,
    show,
    splices,
)
from .values import BUILTINS, Map, at, variant
from .world import App, Fail, Undecided, Violation, World

_OPS = {
    "==": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
    "+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.floordiv, "%": operator.mod,
}  # fmt: skip
Env = dict[str, Any]


class _Return(Exception):
    def __init__(self, value: Any) -> None:
        self.value = value


class _Leave(Exception):
    """`break` or `continue`"""


class Interpreter:
    def __init__(self, program: Program, compiled: Compiler, app: App) -> None:
        self.p, self.app = program, app
        #: which enum each bare variant with fields was resolved to by the checker
        self.enums = {(id(u.holder), u.key, u.pos): u.entity[0] for u in compiled.uses if len(u.entity) == 2}
        self.where: tuple[Any, Any] = ({}, "")

    def text(self, world: World, holder: Any, key: Any, env: Env) -> Any:
        saved, self.where = self.where, (holder, key)
        try:
            return self.expr(world, parse_expr(holder[key]), env)
        finally:
            self.where = saved

    def expr(self, w: World, node: Expr, env: Env) -> Any:
        def go(n: Expr) -> Any:
            return self.expr(w, n, env)

        kind = node[0]
        if kind in ("int", "text", "bool"):
            return node[1]
        if kind == "none":
            return None
        if kind == "hole":
            return w.hole(node[1], dict(env))
        if kind == "name":
            name = node[1]
            if name in env:
                return env[name]
            if name in self.p["tables"]:
                return tuple(w.state["t"][name])
            return tuple(w.state["l"][name]) if name in self.p["effects"] else name
        if kind == "field":
            base, name = go(node[1]), node[2]
            if isinstance(base, str):
                return w.state["t"][base.rsplit("-", 1)[0]][base][name]
            return base[name] if isinstance(base, dict) else getattr(base, name)
        if kind == "index":
            return at(go(node[1]), go(node[2]))
        if kind == "call":
            _, name, args, pos = node
            values = [go(a) for a in args]
            if name in self.p["functions"]:
                return self.call(w, "functions", name, dict(zip(self.p["functions"][name]["params"], values)))
            if name in BUILTINS:
                return BUILTINS[name][2](*values)
            enum = self.enums[(id(self.where[0]), self.where[1], pos)]
            return self.app.schema.shapes[f"{enum}.{name}"](*values)
        if kind == "record":
            return self.app.schema.shapes[node[1]](**{k: go(v) for k, v, _ in node[2]})
        if kind == "list":
            return tuple(go(n) for n in node[1])
        if kind == "map":
            return Map((go(k), go(v)) for k, v in node[1])
        if kind == "not":
            return not go(node[1])
        if kind == "neg":
            return -go(node[1])
        if kind == "or_else":
            value = go(node[1])
            return go(node[2]) if value is None else value
        if kind == "if":
            return go(node[2]) if go(node[1]) else go(node[3])
        if kind == "in":
            return go(node[1]) in go(node[2])
        if kind == "bin":
            op = node[1]
            if op == "and":
                return go(node[2]) and go(node[3])
            if op == "or":
                return go(node[2]) or go(node[3])
            if op == "implies":
                return not go(node[2]) or go(node[3])
            return _OPS[op](go(node[2]), go(node[3]))
        return self.loop(w, node, env)

    def envs(self, w: World, var: str, source: Expr, cond: Expr | None, env: Env) -> Iterator[Env]:
        """One at a time: `any`, `all` and `find` do not look further than they have to."""
        inner = ({**env, var: item} for item in self.expr(w, source, env))
        return (e for e in inner if cond is None or self.expr(w, cond, e))

    def loop(self, w: World, node: Expr, env: Env) -> Any:
        kind = node[0]
        if kind == "all":
            return all(self.expr(w, node[3], e) for e in self.envs(w, node[1], node[2], None, env))
        if kind == "each":
            _, value, var, source, cond, keys = node
            found = self.envs(w, var, source, cond, env)
            for key, desc in reversed(keys):
                found = sorted(found, key=lambda e: self.expr(w, key, e), reverse=desc)
            return tuple(self.expr(w, value, e) for e in found)
        if kind == "map_each":
            _, key, value, var, source, cond = node
            found = self.envs(w, var, source, cond, env)
            return Map((self.expr(w, key, e), self.expr(w, value, e)) for e in found)
        _, var, source, cond, value = node
        found = self.envs(w, var, source, cond, env)
        if kind == "count":
            return sum(1 for _ in found)
        if kind == "any":
            return any(True for _ in found)
        if kind == "find":
            return next((e[var] for e in found), None)
        values = (self.expr(w, value, e) for e in found)
        return sum(values) if kind == "sum" else (min if kind == "min" else max)(values, default=None)

    def block(self, w: World, body: list[Stmt], env: Env) -> None:
        """Run a block. Names it declares vanish after it; assignments stay."""
        inner = dict(env)
        try:
            for i, stmt in enumerate(body):
                try:
                    self.statement(w, stmt, inner)
                except Undecided as stop:
                    if not stop.waiting:
                        stop.waiting.append(self.residual(w, stmt, inner))
                    stop.waiting += print_statements(body[i + 1 :], 0)
                    raise
        finally:
            for name in env:
                env[name] = inner[name]

    def residual(self, w: World, stmt: Stmt, env: Env) -> str:
        """The statement that stopped, with everything already decided replaced by its value."""

        variants = {v for e in self.p["enums"].values() for v in e["variants"]}
        known = {*env, *variants, *self.p["tables"], *self.p["effects"]}

        def bound(node: Any) -> bool:
            """Does it only use names that have a value here, and not a hole?"""
            if not isinstance(node, tuple) or not node:
                return True
            return node[0] != "hole" and (node[0] != "name" or node[1] in known) and all(map(bound, node))

        def reduce(node: Any) -> Any:
            if not isinstance(node, tuple) or not node:
                return node
            if isinstance(node[0], str) and bound(node):
                try:
                    return literal(self.expr(w, node, env))
                except Exception:  # noqa: BLE001 - it would fail: show it as it is
                    return node
            return tuple(map(reduce, node))

        for key in ("value", "cond", "source", "where", "row"):
            if key in stmt and holes_in(parsed := parse_expr(stmt[key])):
                self.where = (stmt, key)
                stmt = {**stmt, key: show(reduce(parsed))}
        return print_statement(stmt)

    def leaves(self, w: World, body: list[Stmt], env: Env) -> bool:
        """Run a loop's body once. Did it `break`?"""
        try:
            self.block(w, body, env)
        except _Leave as how:
            return how.args[0] == "break"
        return False

    def cases(self, w: World, s: Stmt, name: str, values: Any, env: Env) -> None:
        case = next(c for c in s["cases"] if c["case"] in (name, "else"))  # `else` is the last one
        inner = {**env, **dict(zip(case.get("binds", []), values))}
        try:
            self.block(w, case["body"], inner)
        finally:
            env.update({k: inner[k] for k in env})

    def statement(self, w: World, s: Stmt, env: Env) -> None:
        do = s["do"]
        if do in ("let", "var", "assign"):
            env[s["name"]] = self.text(w, s, "value", env)
            if env[s["name"]] is None and "else" in s:
                raise Fail(s["else"])
        elif do == "insert":
            id_ = w.insert(s["table"], **{k: self.text(w, s["values"], k, env) for k in s["values"]})
            if s.get("name"):
                env[s["name"]] = id_
        elif do == "call":
            got = self.call(w, "operations", s["op"], {k: self.text(w, s["args"], k, env) for k in s["args"]})
            if s.get("name"):
                env[s["name"]] = got
        elif do == "set":
            row = self.text(w, s, "row", env)
            w.write(row.rsplit("-", 1)[0], row, s["field"], self.text(w, s, "value", env))
        elif do == "require":
            if not self.text(w, s, "cond", env):
                raise Fail(s["else"])
        elif do == "if":
            self.block(w, s["then"] if self.text(w, s, "cond", env) else s["else"], env)
        elif do == "while":
            while self.text(w, s, "cond", env):
                w.tick()
                if self.leaves(w, s["body"], env):
                    break
        elif do == "for":
            items = [{s["name"]: item} for item in self.text(w, s, "source", env)]
            for item in [i for i in items if "where" not in s or self.text(w, s, "where", {**env, **i})]:
                inner = {**env, **item}
                left = self.leaves(w, s["body"], inner)
                env.update({k: inner[k] for k in env})
                if left:
                    break
        elif do in ("break", "continue"):
            raise _Leave(do)
        elif do == "match":
            value = self.text(w, s, "value", env)
            names = {c["case"] for c in s["cases"]}
            if names <= {"some", "none", "else"}:
                self.cases(w, s, "none" if value is None else "some", [value], env)
            else:
                self.cases(w, s, variant(value), () if isinstance(value, str) else value, env)
        elif do == "perform":
            args = {k: self.text(w, s["args"], k, env) for k in s["args"]}
            self.cases(w, s, w.perform(s["effect"], **args), (), env)
        elif do == "return":
            raise _Return(self.text(w, s, "value", env) if "value" in s else None)
        elif do == "fail":
            raise Fail(s["code"])
        elif do == "hole":
            w.hole(s["name"], dict(env))
        elif do == "emit":
            w.insert("Edit", head=self.fill(w, s, "head", env), code=self.fill(w, s, "text", env))

    def fill(self, w: World, s: Stmt, key: str, env: Env) -> str:
        """A template with its `$` parts evaluated."""
        self.where, out = (s, key), []
        for part in splices(s.get(key, "")):
            out.append(part if isinstance(part, str) else BUILTINS["str"][2](self.expr(w, part[0], env)))
        return "".join(out)

    def call(self, w: World, kind: str, name: str, args: Env) -> Any:
        decl, result = self.p[kind][name], None
        if kind == "functions":
            w.tick()
        try:
            self.block(w, decl["body"], dict(args))
        except _Return as done:
            result = done.value
        except Undecided as stop:
            stop.waiting.append(f"in {name}({', '.join(f'{k}: {show(literal(v))}' for k, v in args.items())})")
            raise
        for i, text in enumerate(decl.get("ensures", [])):
            if not self.text(w, decl["ensures"], i, {**args, "result": result}):
                raise Violation(f"ensures of {name}", text)
        return result


def literal(value: Any) -> Expr:
    """A value as the expression that gives it."""
    if value is None:
        return ("none",)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, int):
        return ("int", value) if value >= 0 else ("neg", ("int", -value))
    if isinstance(value, str):
        return ("text", value)
    if isinstance(value, dict):
        return ("map", tuple((literal(k), literal(v)) for k, v in value.items()))
    if hasattr(value, " names"):
        fields = dict(zip(getattr(value, " names"), map(literal, value)))
        name = type(value).__name__
        return ("call", name, tuple(fields.values()), 0) if getattr(value, " variant") else ("record", name, tuple((k, v, 0) for k, v in fields.items()), 0)
    return ("list", tuple(map(literal, value)))


def interpreted(program: Program) -> App:
    """The same App as `compile_program` gives, with every body interpreted."""
    app, compiled = compile_program(program)
    run = Interpreter(program, compiled, app)

    def routine(kind: str, name: str) -> Any:
        return lambda world, /, **args: run.call(world, kind, name, args)

    for kind in ("functions", "operations"):
        known = getattr(app, kind)
        setattr(app, kind, {name: (params, routine(kind, name)) for name, (params, _) in known.items()})

    def rule(decl: dict[str, Any], key: str) -> Any:
        return lambda w, *args: run.text(w, decl, key, dict(zip(decl["params"], args))) if key in decl else True

    app.laws = {n: (d["params"], rule(d, "where"), rule(d, "expr")) for n, d in program["laws"].items()}
    app.invariants = {
        name: (lambda world, decl=decl: run.text(world, decl, "expr", {})) for name, decl in program["invariants"].items()
    }
    return app

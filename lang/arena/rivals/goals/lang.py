"""Goals: a program states what must be true, and a search finds what to do.

`parse` reads a specification, `Checker` types its expressions, and `Operation`
turns one operation into a plan with open slots: each slot has a list of options,
simplest first. `search.py` picks an option for every slot. `Operation.body` then
writes the result as ordinary statements, which `ifl` compiles.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import permutations
from pathlib import Path
from typing import Any

from ifl.check import BOOL, INT, TEXT, Compiler, Scope, _Bad, pyname
from ifl.host import compile_program
from ifl.syntax import Expr, Parser, Stmt, SyntaxProblem, empty_program, parse_expr, print_declaration, show
from ifl.values import BUILTINS, Type, encode, fits, parse_type
from ifl.world import App, Fail, Violation, World

FILE = "program.goals"
GUARD = "only if"  #: what a slot is called that decides whether a point is skipped
#: a fact in an outcome, with the conditions it holds under
Fact = tuple[tuple[Expr, ...], Expr]
DECLARATIONS = ("enum", "record", "table", "effect", "fn", "operation", "invariant")


class SpecError(Exception):
    """The specification is not valid, or nothing was found that satisfies it."""


# -- reading ------------------------------------------------------------------


class SpecParser(Parser):
    def declaration(self) -> tuple[str, str, dict[str, Any]]:
        if not self.peek(*DECLARATIONS):
            raise self.error(f"expected {', '.join(DECLARATIONS)}; found {self.found()}")
        if not self.peek("fn", "operation"):
            return super().declaration()
        word, line = self.tok[1], self.line
        self.i += 1
        name = self.name()
        decl: dict[str, Any] = {"params": self.params()}
        if word == "fn":
            self.expect("->")
            decl["returns"] = self.type()
            if self.peek("{"):
                raise self.error("a fn is one expression: fn name(...) -> type = <expression>")
            self.expect("=")
            return "functions", name, {**decl, "body": [{"do": "return", "value": self.value(), "line": line}]}
        if self.accept("->"):
            decl["returns"] = self.type()
        return "operations", name, {**decl, **self.clauses()}

    def clauses(self) -> dict[str, list[dict[str, Any]]]:
        self.expect("{")
        out: dict[str, list[dict[str, Any]]] = {"refuse": [], "perform": [], "after": [], "change": []}
        while True:
            self.skip()
            if self.accept("}"):
                self.notes = []
                return out
            line, word = self.line, self.tok[1]
            if word not in out:
                raise self.error(f"expected refuse, perform, after or change, found {self.found()}: say what must hold, not how")
            self.i += 1
            clause: dict[str, Any] = {"line": line}
            if word == "refuse":
                clause["code"] = self.name("an error code")
                if self.accept("after"):
                    clause["on"] = self.outcome()
                else:
                    self.expect("when")
                    clause["when"] = self.value()
            elif word == "perform":
                clause |= {"effect": self.name("an effect"), "args": self.args() if self.peek("(") else {}}
                clause["when"] = self.value() if self.accept("when") else None
            elif word == "change":
                clause["target"] = self.value()
            else:
                clause["on"] = self.outcome()
                self.expect(":")
                clause["expr"] = self.value()
            out[word].append(clause)
            self.end_line()

    def outcome(self) -> list[str]:
        """`[effect] outcome`"""
        words = []
        while self.tok[0] == "name":
            words.append(self.name("an outcome"))
        return words


def parse(text: str) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[int, int]]]:
    """The declarations, and where each one starts and ends in the text."""
    parser, program, spans = SpecParser(text), empty_program(), {}
    try:
        while True:
            while parser.tok[0] == "nl" or parser.tok[1] == ";":
                parser.i += 1
            start = parser.tok[3]
            parser.skip()
            if parser.tok[0] == "end":
                return program, spans
            note, line = parser.take_notes(), parser.line
            kind, name, decl = parser.declaration()
            if name in spans or name in ("before", "result"):
                raise SyntaxProblem(f"{name} is " + ("declared twice" if name in spans else "built in"), line)
            spans[name] = (start, parser.tok[3])
            parser.end_line()
            program[kind][name] = {**({"doc": note} if note else {}), **decl, "line": line}
    except SyntaxProblem as exc:
        raise SpecError(str(exc)) from None


# -- expressions --------------------------------------------------------------


def walk(node: Any) -> Iterator[Expr]:
    if isinstance(node, tuple):
        if node and isinstance(node[0], str):
            yield node
        for part in node:
            yield from walk(part)


#: where these expressions name their variable
BINDS = {"each": 2, "map_each": 3, **dict.fromkeys(("any", "all", "count", "find", "sum", "min", "max"), 1)}


def names_in(node: Expr) -> set[str]:
    """The names that an expression takes from its surroundings."""
    bound = {n[BINDS[n[0]]] for n in walk(node) if n[0] in BINDS}
    return {n[1] for n in walk(node) if n[0] == "name" and isinstance(n[1], str)} - bound


def swap(node: Any, change: Any) -> Any:
    """Replace each sub-expression for which `change` returns something."""
    if not isinstance(node, tuple):
        return node
    if node and isinstance(node[0], str) and (new := change(node)) is not None:
        return new
    return tuple(swap(part, change) for part in node)


def is_before(node: Expr) -> bool:
    return node[0] == "call" and node[1] == "before" and len(node[2]) == 1


def now(node: Expr) -> Expr:
    """Without `before(...)`: right as long as nothing has been changed yet."""
    return swap(node, lambda n: now(n[2][0]) if is_before(n) else None)


def both(conds: tuple[Expr, ...]) -> Expr | None:
    out = None
    for cond in conds:
        out = ("bin", "and", out, cond) if out else cond
    return out


def claims(node: Expr, conds: tuple[Expr, ...] = ()) -> Iterator[Fact]:
    """The single facts in an outcome, each with the conditions it holds under."""
    if node[0] == "bin" and node[1] == "and":
        yield from claims(node[2], conds)
        yield from claims(node[3], conds)
    elif node[0] == "bin" and node[1] == "implies":
        yield from claims(node[3], (*conds, node[2]))
    elif node[0] == "if":
        yield from claims(node[2], (*conds, node[1]))
        yield from claims(node[3], (*conds, ("not", node[1])))
    else:
        yield conds, node


def subject(node: Expr) -> Expr | None:
    """What a fact is about: `x.f` in `x.f == 1`, `x.f in [..]`, `x.f` and `not x.f`."""
    node = node[1] if node[0] in ("not", "in") else node[2] if node[0] == "bin" else node
    return node if node[0] in ("field", "name") else None


def equal_to(target: str, facts: list[Fact], otherwise: list[str]) -> list[Expr]:
    """Expressions that would make the facts about `target` true; `otherwise` is for when no condition holds."""
    plain: list[Expr] = []
    under: list[tuple[Expr, Expr]] = []
    for conds, node in facts:
        found: list[Expr] = []
        if node[0] == "bin" and node[1] == "==":
            for one, other in (node[2:], node[:1:-1]):
                rest = swap(other, lambda n: ("none",) if is_before(n) else None)
                if show(one) == target and target not in {show(n) for n in walk(rest) if n[0] in ("field", "name")}:
                    found.append(other)
        elif node[0] == "in" and show(node[1]) == target and node[2][0] == "list":
            found += node[2][1]
        elif show(node) == target or (node[0] == "not" and show(node[1]) == target):
            found.append(("bool", node[0] != "not"))
        if conds and found:
            under.append((both(conds), found[0]))  # type: ignore[arg-type]
        else:
            plain += found
    if under:
        last = under.pop() if len(under) > 1 and under[-1][0] == ("not", under[-2][0]) else None
        for choice in [last[1]] if last else map(parse_expr, otherwise):
            for cond, value in reversed(under):
                choice = ("if", cond, value, choice)
            plain.append(choice)
    return plain


class Checker(Compiler):
    """`ifl` expressions, plus `before(...)` in outcomes."""

    allow_before = False

    def x_hole(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        raise self.bad("leave a decision open by not mentioning it, not with `?`")

    def x_call(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        if node[1] != "before":
            return super().x_call(node, scope, want)
        if not self.allow_before:
            raise self.bad("before(...) only makes sense in an `after` line")
        if len(node[2]) != 1 or "result" in names_in(node[2][0]):
            raise self.bad("before(...) takes one expression, without `result`, which did not exist yet")
        type_, code = self.expr(node[2][0], scope, want)
        return type_, f"(lambda db: {code})(db0)"

    def function(self, text: str, want: Type | None, scope: Scope) -> tuple[Type, Any]:
        """Check an expression; return its type and a callable(db, db0, **scope)."""
        type_, code = self.typed({"it": text}, "it", want, scope)
        args = "".join(f", {pyname(n)}=None" for n in scope)
        return type_, eval(f"lambda db, db0{args}, **_: {code}", self.python)

    def attempt(self, text: str, want: Type | None, scope: Scope) -> Any:
        """The callable, or None if the expression does not fit here."""
        known = len(self.problems)
        try:
            return self.function(text, want, scope)[1]
        except _Bad:
            del self.problems[known:]
            return None


# -- plans with open slots ----------------------------------------------------


@dataclass
class Slot:
    where: str  #: "capture, after charge unknown"
    what: str  #: "payment.status"
    options: list[str | None]  #: simplest first; None leaves things as they are
    run: list[Any]
    plain: bool = True  #: can be hidden, to see whether it matters
    guess: bool = False  #: the specification does not say what this is


@dataclass
class Write:
    """Set fields of a row."""

    row: str
    table: str
    find: Any
    fields: list[tuple[str, int]]  #: field, slot

    def run(self, engine: Any, world: World, db0: World, env: dict[str, Any]) -> None:
        row = self.find(world, db0, **env)
        for name, slot in self.fields:
            old = world.read(self.table, row, name)
            value = engine.value(slot, world, db0, env, old)
            if value is not old:
                world.write(self.table, row, name, value)

    def show(self, picked: Any) -> list[Stmt]:
        row = picked.row if self.row == "result" else self.row
        return [{"do": "set", "row": row, "field": f, "value": v} for f, s in self.fields if (v := picked(s)) is not None]


@dataclass
class Insert:
    """Create a row, if the slot says so."""

    table: str
    fields: list[tuple[str, int]]
    slot: int
    when: Any = None
    condition: str | None = None  #: the text of `when`

    def values(self, engine: Any, world: World, db0: World, env: dict[str, Any]) -> dict[str, Any]:
        columns = world.app.tables[self.table]
        return {f: engine.value(s, world, db0, env, columns[f][1]) for f, s in self.fields}

    def run(self, engine: Any, world: World, db0: World, env: dict[str, Any]) -> None:
        if (not self.when or self.when(world, db0, **env)) and engine.value(self.slot, world, db0, env):
            world.insert(self.table, **self.values(engine, world, db0, env))

    def insert(self, picked: Any) -> Stmt:
        return {"do": "insert", "table": self.table, "values": {f: v for f, s in self.fields if (v := picked(s)) is not None}}

    def show(self, picked: Any) -> list[Stmt]:
        if picked(self.slot) is None:
            return []
        out = [self.insert(picked)]
        for cond in (picked(self.slot), self.condition):
            if cond and cond != "true":
                out = [{"do": "if", "cond": picked.plain(cond), "then": out, "else": []}]
        return out


@dataclass
class Each:
    """Do something for every row that a condition selects."""

    var: str
    table: str
    where: str | None
    find: Any
    items: list[Any]

    def run(self, engine: Any, world: World, db0: World, env: dict[str, Any]) -> None:
        for row in self.find(world, db0, **env):
            for item in self.items:
                item.run(engine, world, db0, {**env, pyname(self.var): row})

    def show(self, picked: Any) -> list[Stmt]:
        body = [s for item in self.items for s in item.show(picked)]
        where = {"where": self.where} if self.where else {}
        return [{"do": "for", "name": self.var, "source": self.table, **where, "body": body}] if body else []


@dataclass
class Guard:
    """Another operation may have run while an effect was under way: is there still something to do?"""

    slot: int
    items: list[Any]

    def run(self, engine: Any, world: World, db0: World, env: dict[str, Any]) -> None:
        if engine.value(self.slot, world, db0, env, True):
            for item in self.items:
                item.run(engine, world, db0, env)

    def show(self, picked: Any) -> list[Stmt]:
        body, cond = [s for item in self.items for s in item.show(picked)], picked(self.slot)
        return [{"do": "if", "cond": cond, "then": body, "else": []}] if cond and body else body


@dataclass
class Refusal:
    code: str

    def run(self, *_: Any) -> None:
        raise Fail(self.code)

    def show(self, picked: Any) -> list[Stmt]:
        return [{"do": "fail", "code": self.code}]


@dataclass
class Step:
    """An effect, and what is done after each of its outcomes."""

    effect: str
    args: list[tuple[str, int]]
    when: Any  #: is it performed at all?
    condition: str | None
    then: dict[str, list[Any]]


@dataclass
class Clause:
    """One fact of an `after` line."""

    effect: str | None
    outcome: str | None
    label: str
    test: Any
    fact: Fact


class Operation:
    def __init__(self, lang: Language, name: str, decl: dict[str, Any]) -> None:
        self.lang, self.name, self.decl, self.check = lang, name, decl, lang.check
        check, self.tables, self.effects = lang.check, lang.check.p["tables"], lang.check.p["effects"]
        self.scope = {n: check.type(decl["params"], n) for n in decl["params"]}
        returns = check.type(decl, "returns") if "returns" in decl else None
        self.inside = {**self.scope, "result": returns} if returns else self.scope
        if "result" in self.scope:
            raise check.bad("`result` is what an operation returns; give the parameter another name")
        self.refuse = [(c["code"], c["when"], self.fn(c["when"], BOOL, self.scope, c)) for c in decl["refuse"] if "when" in c]
        performed = [p["effect"] for p in decl["perform"]]
        self.fails = {self.outcome(c, performed): c["code"] for c in decl["refuse"] if "on" in c}
        for clause in decl["perform"]:
            self.at(clause)
            check.member("this program", clause["effect"], self.effects, "effect")
            if performed.count(clause["effect"]) > 1:
                raise check.bad(f"performs {clause['effect']} twice, so its outcomes could not be told apart")
        check.allow_before = True
        self.after = [c for clause in decl["after"] for c in self.clauses(clause, performed)]
        self.facts = [c.fact for c in self.after]
        self.facts += [f for fact in self.facts if (found := self.each_row(*fact)) and not found[2] for f in found[1]]
        self.at(decl)
        if not decl["after"] and not performed:
            check.problem("says nothing about what it does: add an `after` or `perform` line")
        if returns and not any("result" in names_in(c.fact[1]) for c in self.after):
            check.problem("returns something, so an `after` line must say what `result` is")
        self.plan(returns)
        check.allow_before = False

    # -- helpers
    def at(self, clause: dict[str, Any]) -> None:
        self.check.here, self.check.line = self.name, clause.get("line")

    def fn(self, text: str, want: Type | None, scope: Scope, clause: dict[str, Any] | None = None) -> Any:
        if clause:
            self.at(clause)
        return self.check.function(text, want, scope)[1]

    def outcome(self, line: dict[str, Any], performed: list[str]) -> tuple[str | None, str | None]:
        """What `after [effect] [outcome]` stands for."""
        on = line["on"]
        self.at(line)
        effect = on[0] if len(on) == 2 else None
        known = {o for e in performed if effect in (None, e) for o in (*self.effects[e]["outcomes"], "unknown")}
        if len(on) > 2 or (effect and effect not in performed) or (on and on[-1] not in known) or not (on or "expr" in line):
            can = f", which can end in {', '.join(sorted(known))}" if known else ""
            raise self.check.bad(f"`after {' '.join(on)}`: this operation performs {', '.join(performed) or 'no effect'}{can}")
        return effect, on[-1] if on else None

    def clauses(self, line: dict[str, Any], performed: list[str]) -> Iterator[Clause]:
        """`after [effect] [outcome]: a and b` is two clauses."""
        effect, outcome = self.outcome(line, performed)
        for conds, node in claims(parse_expr(line["expr"])):
            text = show(("bin", "implies", both(conds), node) if conds else node)
            test = self.fn(text, BOOL, self.inside, line)
            parts = [node[1]] if node[0] == "in" else [e for e in node[2:] if e[0] != "name"] if node[0] == "bin" else []
            test.parts = [(show(e), self.fn(show(e), None, self.inside)) for e in parts]
            yield Clause(effect, outcome, f"{' '.join([f'{self.name}, after', *line['on']])}: {text}", test, (conds, node))

    def slot(self, where: str, what: str, texts: list[str | None], want: Type, scope: Scope, guess: bool = False) -> int:
        """Add a slot, with those options that fit there."""
        slot = Slot(f"{self.name}, {where}", what, [], [], want[0] != "opt", guess)
        for text in dict.fromkeys(texts):
            run = self.check.attempt(text, want, scope) if text else None
            if run or text is None:
                slot.options.append(text)
                slot.run.append(run)
        if not slot.options:
            raise self.check.bad(f"nothing at hand fits {what}; say what it is in an `after` or `perform` line")
        self.lang.slots.append(slot)
        return len(self.lang.slots) - 1

    def atoms(self, want: Type, scope: Scope, near: str) -> list[str]:
        """Short expressions of a type: what has the same name first, then constants of an enum, then the rest."""
        p, base = self.check.p, want[1] if want[0] == "opt" else want
        have = list(scope.items())
        for name, type_ in scope.items():
            if type_[0] == "ref":
                have += [(f"{name}.{f}", parse_type(d["type"])) for f, d in self.tables[type_[1]]["fields"].items()]
        texts = [t for t, type_ in have if fits(type_, want)]
        same = [t for t in texts if t.rpartition(".")[2] == near]
        for name, decl in p["functions"].items():
            if fits(parse_type(decl["returns"]), want):
                args = [next((n for n, t in scope.items() if fits(t, parse_type(w))), "") for w in decl["params"].values()]
                texts += [f"{name}({', '.join(args)})"] if all(args) else []
        constants: list[str] = ["none"] if want[0] == "opt" else []
        if base[0] == "named" and base[1] in p["enums"]:
            constants += [v for v, fields in p["enums"][base[1]]["variants"].items() if not fields]
        elif base == BOOL:
            constants += ["true", "false"]
        written = {show(n) for c in self.after for n in walk(c.fact[1]) if n[0] == base[0] and base in (INT, TEXT)}
        return list(dict.fromkeys([*same, *constants, *texts, *sorted(written)]))

    def solved(self, target: str, facts: list[Fact], scope: Scope | None = None, otherwise: list[str] | None = None) -> list[str]:
        """What `target` has to be for the facts to hold; without a scope, nothing has been changed yet."""
        out, inner = [], set(scope or ()) - set(self.scope)
        for e in equal_to(target, facts, otherwise or [target]):
            then = [show(now(e))]  # `before(x)` read again, in case something else changed x since
            if scope is not None and not any(names_in(n) & inner for n in walk(e) if is_before(n)):
                then.insert(1 if "." in target else 0, show(e))
            out += then
        return out

    def values(
        self, target: str, row: tuple[str, str] | None, want: Type, scope: Scope, first: bool, due: list[Fact], other: list[Fact]
    ) -> tuple:
        """Options for one value: what makes the due facts true, and what else fits."""
        solved, rest = (self.solved(target, facts, None if first else scope) for facts in (due, [*other, *self.facts]))
        choice = want == BOOL or want[0] == "named"
        if solved + rest and not choice:  # no need to guess
            return solved, rest
        simple = [t for t in self.atoms(want, scope, target.rpartition(".")[2]) if t != target]
        more: list[str] = []
        if want == INT:
            more = [f"{a} {op} {b}" for a, b in permutations([target, *simple], 2) for op in "+-"][:60]
        elif row and choice:  # was an effect applied to this row?
            var = next(v for v in ("c", "done", "applied_") if v not in scope)
            tests = [f"any({var} in {e} where {var}.{p} == {row[0]})" for e, d in self.effects.items()
                     for p, t in d["params"].items() if t == f"ref {row[1]}"]  # fmt: skip
            more = [f"if {test} then {a} else {b}" for test in tests for a, b in permutations(simple, 2)]
        return solved, rest + simple + more

    # -- the plan
    def plan(self, returns: Type | None) -> None:
        performs, general = self.decl["perform"], [c.fact for c in self.after if not c.outcome]
        self.targets = self.find_targets()
        self.row = self.new_result(returns[1], general) if returns and returns[0] == "ref" else None
        scope = self.inside if self.row else self.scope
        start = f"before {performs[0]['effect']}" if performs else "at the start"
        self.before = self.stage(start, general, [], scope, True)
        self.without = self.stage("if nothing is performed", general, [], scope, True) if any(p["when"] for p in performs) else []
        self.steps = [self.step(clause, clause is performs[-1], general, scope) for clause in performs]
        self.answer = None
        if returns and not self.row:
            solved, rest = self.values("result", None, returns, self.scope, False, general, [])
            self.answer = self.slot("at the end", "result", solved + rest, returns, self.scope, guess=not solved)

    def step(self, clause: dict[str, Any], last: bool, general: list[Fact], scope: Scope) -> Step:
        effect, given, args = clause["effect"], clause["args"], []
        params = self.effects[effect]["params"]
        self.at(clause)
        for name in given:
            self.check.member(effect, name, params, "parameter")
        for name, type_ in ((n, parse_type(t)) for n, t in params.items()):
            if name in given:
                self.fn(given[name], type_, scope)
            options = [given[name]] if name in given else self.atoms(type_, dict(reversed(scope.items())), name)
            args.append(
                (name, self.slot(f"performing {effect}", f"{effect}.{name}", options, type_, scope, guess=name not in given))
            )
        when, then = self.fn(clause["when"], BOOL, self.scope) if clause["when"] else None, {}
        for outcome in [*self.effects[effect]["outcomes"], "unknown"]:
            meant = (None, effect) if last or outcome != "ok" else (effect,)
            due = [c.fact for c in self.after if c.outcome == outcome and c.effect in meant]
            code = self.fails.get((effect, outcome)) or self.fails.get((None, outcome))
            then[outcome] = [Refusal(code)] if code else self.stage(f"after {effect} {outcome}", due, general, scope, False)
        return Step(effect, args, when, clause["when"], then)

    def find_targets(self) -> dict[tuple | None, dict[str, dict[str, None]]]:
        """The fields that outcomes are about: loop (None if there is none) -> row -> fields. Nothing else is changed."""
        out: dict[tuple | None, dict[str, dict[str, None]]] = {None: {}}
        self.may_change, self.later = set(), {c.fact[1] for c in self.after if c.outcome}
        for line in self.decl["change"]:
            self.at(line)
            target = parse_expr(line["target"])
            if target[0] != "field":
                raise self.check.bad(f"change {line['target']}: name a field of a row, such as payment.status")
            self.may_change.add(line["target"])
            self.later.add(target)
            out[None].setdefault(show(target[1]), {})[target[2]] = None
        #: fields of a new row that may change after an effect
        self.later = {about[2] for node in self.later if (about := subject(node)) and about[0] == "field"}
        for conds, node in (c.fact for c in self.after):
            about = subject(node)
            if about and about[0] == "field" and names_in(about) <= set(self.inside):
                out[None].setdefault(show(about[1]), {})[about[2]] = None
            if quantified := self.each_row(conds, node):
                key, facts, negated = quantified
                for _, fact in facts:
                    about = subject(fact)
                    if about and about[0] == "field" and key[0] in names_in(about) and not (negated and self.compares(fact)):
                        out.setdefault(key, {}).setdefault(show(about[1]), {})[about[2]] = None
        return out

    def each_row(self, conds: tuple[Expr, ...], node: Expr) -> tuple[tuple, list[Fact], bool] | None:
        """`all x in T where C: D` or `not any(x in T where C)`: the rows that C selects have to change.

        Returns (x, T, C), the facts in D or C, and whether it was the second form."""
        negated = node[0] == "not" and node[1][0] == "any"
        if negated:
            _, var, source, body, _ = node[1]
            conds, body = (*conds, body) if body else conds, body or ("bool", True)
        elif node[0] == "all":
            _, var, source, body = node
            if body[:2] == ("bin", "implies"):
                conds, body = (*conds, body[2]), body[3]
        else:
            return None
        source, cond = now(source), both(tuple(now(c) for c in conds))
        return ((var, source[1], cond and show(cond)), list(claims(body)), negated) if source[0] == "name" else None

    def compares(self, fact: Expr) -> bool:
        """Is this fact about something else in the program, not a constant?"""
        side = fact[2] if fact[0] == "in" else fact[3] if fact[0] == "bin" else ("none",)
        return bool(names_in(side) & set(self.inside)) or any(n[0] == "field" for n in walk(side))

    def new_result(self, table: str, general: list[Fact]) -> Insert:
        """The row to return: new, or found by what outcomes say about it, or some other row."""
        fields = self.new_row("result", table, general, self.scope)
        always = [f for f in general if not f[0]]
        settled = {f: e[0] for f in self.tables[table]["fields"] if (e := self.solved(f"result.{f}", always))}
        #: what a row that is found, not created, is changed to; only `change` lines allow that
        self.update = {f: e for f, e in settled.items() if f"result.{f}" in self.may_change}
        keys = " and ".join(f"it.{f} == {e}" for f, e in settled.items() if f not in self.update)
        solved = self.solved("result", general)
        texts = ["true", *([f"find(it in {table} where {keys})"] if keys else []), *self.atoms(("ref", table), self.scope, "")]
        number = self.slot("at the start", "result", [*solved, *texts], ("any",), self.scope)
        slot = self.lang.slots[number]
        new = slot.options.index("true")
        slot.options[new], slot.run[new] = "new", None
        return Insert(table, fields, number)

    def new_row(self, name: str, table: str, facts: list[Fact], scope: Scope) -> list[tuple[str, int]]:
        out, about = [], {show(a) for _, node in [*facts, *self.facts] if (a := subject(node))}
        for f, spec in self.tables[table]["fields"].items():
            type_, kept = parse_type(spec["type"]), [None] if "default" in spec else []
            if kept and f"{name}.{f}" not in about:  # nothing is said, so the default stands
                out.append((f, self.slot(f"new {table}", f"{table}.{f}", [None], type_, scope)))
                continue
            otherwise = [spec["default"]] if kept else []
            otherwise += [t for t in self.atoms(type_, scope, f) if t not in otherwise]
            solved = self.solved(f"{name}.{f}", facts, None, otherwise)
            rest = self.values(f"{name}.{f}", None, type_, scope, True, facts, [])[1]
            texts = [*solved, *kept, *rest]
            out.append((f, self.slot(f"new {table}", f"{table}.{f}", texts, type_, scope, not kept and not solved)))
        return out

    def stage(self, where: str, due: list[Fact], other: list[Fact], scope: Scope, first: bool) -> list[Any]:
        """What may be done at one point: change the fields and create the rows that outcomes are about.

        `due` are the facts to make true here, if possible; `other` facts may have been taken care of already."""
        self.at(self.decl)
        items = self.changes(where, self.targets[None], due, other, scope, first)
        loops: dict[tuple, tuple[list, list]] = {key: ([], []) for key in self.targets if key}
        for i, facts in enumerate((due, other)):
            for fact in facts:
                if quantified := self.each_row(*fact):
                    key, about, negated = quantified
                    loops.setdefault(key, ([], []))[i].extend([] if negated else about)
        for key, about in loops.items():
            var, table, cond = key
            body = self.changes(where, self.targets.get(key, {}), *about, {**scope, var: ("ref", table)}, first)
            find = self.fn(f"[{var} for {var} in {table}{f' where {cond}' if cond else ''}]", None, scope)
            items += [Each(var, table, cond, find, body)] if body else []
        if first or not items:
            return items
        states = [f"{row}.{f} == {v}" for row, names in self.targets[None].items() if row in self.scope for f in names
                  for v in self.atoms(self.check.function(f"{row}.{f}", None, scope)[0], {}, "")]  # fmt: skip
        return [Guard(self.slot(where, GUARD, [None, *states], BOOL, scope), items)] if states else items

    def changes(self, where: str, rows: dict, due: list[Fact], other: list[Fact], scope: Scope, first: bool) -> list[Any]:
        items: list[Any] = []
        for row, names in rows.items():
            type_, find = self.check.function(row, None, scope)
            if type_[0] != "ref":
                raise self.check.bad(f"{row} is not a row, so none of its fields can change")
            slots, fields = [], self.tables[type_[1]]["fields"]
            for name in names:
                self.check.member(type_[1], name, fields, "field")
                if row != "result" or (name in self.later and not first):  # else it was settled when the row was created
                    want, target = parse_type(fields[name]["type"]), f"{row}.{name}"
                    solved, rest = self.values(target, (row, type_[1]), want, scope, first, due, other)
                    slots.append((name, self.slot(where, target, [*solved, None, *rest], want, scope)))
            items += [Write(row, type_[1], find, slots)] if slots else []
        for conds, node in due + other:
            found = node[2] if node[0] == "bin" and node[2][0] == "count" else node
            if found[0] in ("any", "count") and now(found[2])[0] == "name" and (table := now(found[2])[1]) in self.tables:
                var, cond = found[1], now(found[3]) if found[3] else None
                fields = self.new_row(var, table, list(claims(cond)) if cond else [], scope)
                absent = f"not any({var} in {table}{f' where {show(cond)}' if cond else ''})"
                texts = [None, absent, "true"] if first or (conds, node) in other else [absent, None, "true"]
                slot = self.slot(where, f"insert {table}", texts, BOOL, scope)
                given = show(both(conds)) if conds else None  # type: ignore[arg-type]
                items.append(Insert(table, fields, slot, self.fn(given, BOOL, scope) if given else None, given))
        return items

    # -- running it with the options that the engine has picked
    def run(self, engine: Any, world: World, /, **args: Any) -> Any:
        env, db0, result = {pyname(k): v for k, v in args.items()}, world.start, pyname("result")  # type: ignore[attr-defined]
        for code, _, refused in self.refuse:
            if refused(world, db0, **env):
                raise Fail(code)
        due = [step for step in self.steps if not step.when or step.when(world, db0, **env)]
        if self.row:
            row, values = engine.value(self.row.slot, world, db0, env), self.row.values(engine, world, db0, env)
            for name in self.update if row else ():
                world.write(self.row.table, row, name, values[name])
            env[result] = row or world.insert(self.row.table, **values)
        for item in self.before if due or not self.steps else self.without:
            item.run(engine, world, db0, env)
        for step in due:
            got = world.perform(step.effect, **{n: engine.value(s, world, db0, env) for n, s in step.args})
            for item in step.then[got]:
                item.run(engine, world, db0, env)
            if got != "ok":
                break
        return env.get(result) if self.answer is None else engine.value(self.answer, world, db0, env)

    def watch(self, world: World, args: dict[str, Any], result: Any, judge: Any) -> None:
        """Check the outcomes, unless another operation ran in between: then only invariants apply."""
        if world.app.calls != world.ticket:  # type: ignore[attr-defined]
            return
        env, done = {pyname(k): v for k, v in args.items()} | {pyname("result"): result}, world.done  # type: ignore[attr-defined]
        for c in self.after:
            if not c.outcome or (done and ((c.effect, c.outcome) in done if c.effect else done[-1][1] == c.outcome)):
                judge(c.label, c.test, world, world.start, **env)  # type: ignore[attr-defined]

    # -- writing it down as statements
    def body(self, option: Any) -> dict[str, Any]:
        picked = Writer(self, option)

        def shown(items: list[Any]) -> list[Stmt]:
            return [s for item in items for s in item.show(picked)]

        def steps(rest: list[Step]) -> list[Stmt]:
            if not rest:
                return []
            step, more = rest[0], steps(rest[1:])
            cases = [{"case": o, "body": shown(items) + (more if o == "ok" else [])} for o, items in step.then.items()]
            stmt = {"do": "perform", "effect": step.effect, "args": {n: picked(s) for n, s in step.args}, "cases": cases}
            return [{"do": "if", "cond": f"{step.effect}_due", "then": [stmt], "else": more}] if step.when else [stmt]

        head: list[Stmt] = [
            {"do": "if", "cond": cond, "then": [{"do": "fail", "code": code}], "else": []} for code, cond, _ in self.refuse
        ]
        dues = [{"do": "let", "name": f"{s.effect}_due", "value": s.condition} for s in self.steps if s.when]
        rest, otherwise = shown(self.before), shown(self.without)
        if len(dues) == len(self.steps) > 0 and rest + otherwise:
            rest = [{"do": "if", "cond": " or ".join(d["name"] for d in dues), "then": rest, "else": otherwise}]
        rest += steps(self.steps)
        if self.row:
            how, row = picked(self.row.slot), picked.row
            rest.append({"do": "return", "value": row})
            new = {**self.row.insert(picked), "name": row}
            if how.startswith("find("):
                sets = [{"do": "set", "row": row, "field": f, "value": e} for f, e in self.update.items()]
                cases = [{"case": "some", "binds": [row], "body": sets + rest}, {"case": "none", "body": [new, *rest]}]
                rest = [{"do": "match", "value": how, "cases": cases}]
            else:
                rest = [new if how == "new" else {"do": "let", "name": row, "value": how}, *rest]
        elif self.answer is not None:
            rest.append({"do": "return", "value": picked(self.answer)})
        lets = [{"do": "let", "name": name, "value": text} for text, name in picked.lets.items()]
        can = {"can": [s.effect for s in self.steps]} if self.steps else {}
        returns = {"returns": self.decl["returns"]} if "returns" in self.decl else {}
        return {"params": self.decl["params"], "body": head + lets + dues + rest, **can, **returns}


class Writer:
    """Turns options into plain expressions: `result` and `before(...)` become variables."""

    def __init__(self, op: Operation, option: Any) -> None:
        self.option, self.lets = option, {}
        self.row = next(n for n in ("row", "the_row", "row_") if n not in op.scope)

    def __call__(self, slot: int) -> str | None:
        text = self.option(slot)
        return text if text in (None, "new") else self.plain(text)

    def plain(self, text: str) -> str:
        def change(node: Expr) -> Expr | None:
            if node[:2] == ("name", "result"):
                return ("name", self.row, 0)
            if not is_before(node):
                return None
            inner = now(node[2][0])
            return ("name", self.lets.setdefault(show(inner), f"was_{len(self.lets) + 1}"), 0)

        return show(swap(parse_expr(text), change))


# -- a whole program ----------------------------------------------------------


class Watched(World):
    """Remembers how it started, which outcomes it saw, and whether anything ran meanwhile."""

    def __init__(self, app: App, state: Any, env: Any, fuel: int = 1_000_000) -> None:
        super().__init__(app, state, env, fuel)
        self.start = object.__new__(World)
        self.start.app, self.start.state, self.start.env, self.start.fuel = app, self._saved, env, fuel
        self.done: list[tuple[str, str]] = []
        app.calls = self.ticket = getattr(app, "calls", 0) + 1  # type: ignore[attr-defined]

    def perform(self, effect: str, /, **args: Any) -> str:
        self.done.append((effect, "crash"))
        self.done[-1] = (effect, super().perform(effect, **args))
        return self.done[-1][1]


def measured(test: Any, *args: Any, **env: Any) -> str:
    """The values that an outcome compares."""
    return ", ".join(f"{text} is {encode(run(*args, **env))}" for text, run in getattr(test, "parts", ()))


class Language:
    """A checked specification, with a plan for every operation."""

    def __init__(self, text: str) -> None:
        self.spec, self.spans = parse(text)
        base = {**self.spec, "operations": {}}
        self.check = check = Checker(base)
        self.slots: list[Slot] = []
        self.operations: dict[str, Operation] = {}
        if not check.problems:
            check.python = {}  # type: ignore[attr-defined]
            exec(compile(check.source, "<goals>", "exec", dont_inherit=True), check.python)  # noqa: S102 - our own output
            for name, decl in self.spec["operations"].items():
                check.enter(name, decl)
                try:
                    if name in BUILTINS:
                        raise check.bad(f"{name!r} is built in; choose another name")
                    self.operations[name] = Operation(self, name, decl)
                except _Bad:
                    pass
        if check.problems:
            raise SpecError("\n".join(dict.fromkeys(map(str, check.problems))))
        self.base = compile_program(base)[0]

    def program(self, option: Any) -> dict[str, Any]:
        return {**self.spec, "operations": {n: op.body(option) for n, op in self.operations.items()}}

    def app(self, option: Any) -> App:
        """The program as it was found, with every outcome checked on every call."""
        app, _ = compile_program(self.program(option))

        def judge(label: str, holds: Any, *args: Any, **env: Any) -> None:
            if not holds(*args, **env):
                raise Violation(label, measured(holds, *args, **env))

        def guarded(op: Operation, body: Any) -> Any:
            def run(world: World, /, **args: Any) -> Any:
                result = body(world, **args)
                op.watch(world, args, result, judge)
                return result

            return run

        app.operations = {n: (params, guarded(self.operations[n], body)) for n, (params, body) in app.operations.items()}
        app.world = Watched
        return app

    def may_change(self, name: str) -> list[str]:
        found = (
            s.what for s in self.slots if s.where.startswith((f"{name}, at the start", f"{name}, before ", f"{name}, after "))
        )
        return [what for what in dict.fromkeys(found) if what != GUARD]

    def show(self, name: str, option: Any) -> str:
        """What was found for an operation; its refusals are left out, as they are in the specification."""
        decl, refusals = self.operations[name].body(option), len(self.operations[name].refuse)
        note = [{"note": f"after the refusals ({refusals})", **decl["body"][refusals]}] if refusals else []
        return print_declaration("operations", name, {**decl, "body": [*note, *decl["body"][refusals + len(note) :]]})


def load(directory: str | Path, seconds: float = 120) -> App:
    from .search import implement

    return implement(Path(directory), seconds=seconds).app

"""Static checking, facts about each declaration, and compilation to Python.

These are one pass because they need the same thing: what every name refers to.
The pass also records each use of each name, which is what renaming and finding
references work from.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from .syntax import KINDS, RESERVED, Expr, Program, Stmt, blocks, parse_expr, splices
from .values import BUILTINS, SCALARS, Type, fits, join, parse_type, show_type

Scope = dict[str, Type]
INT, TEXT, BOOL, NONE, ANY = ("int",), ("text",), ("bool",), ("none",), ("any",)


@dataclass
class Problem:
    where: str
    message: str
    line: int | None = None

    def __str__(self) -> str:
        return f"{self.where}{f' (line {self.line})' if self.line else ''}: {self.message}"


@dataclass
class Use:
    """One mention of a name. `pos` is its offset in the text `holder[key]`,
    None if it is the whole value, or -1 if it is the key itself."""

    entity: tuple[str, ...]
    where: str
    holder: Any
    key: Any
    pos: int | None = None


@dataclass
class Facts:
    """What a declaration can touch, including through what it calls.

    `Table.field` is a field, `Table.*` is which rows exist, and a bare effect
    name is the set of its applied calls."""

    reads: set[str] = field(default_factory=set)
    writes: set[str] = field(default_factory=set)
    effects: set[str] = field(default_factory=set)
    fails: set[str] = field(default_factory=set)
    calls: set[str] = field(default_factory=set)
    #: can stop with an error of its own: `ensures`, or division by a variable
    partial: bool = False
    #: open decisions that running it can reach
    holes: set[str] = field(default_factory=set)


@dataclass
class Hole:
    """An open decision: what is needed, and what is there to decide it with."""

    where: str
    type: Type | None  #: None for a hole that stands for statements
    scope: Scope


class _Bad(Exception):
    """A problem was recorded; give up on this statement."""


def pyname(name: str) -> str:
    """A program's variables cannot collide with Python's names or with ours."""
    return f"v_{name}"


def ends(body: list[Stmt]) -> bool:
    """Does every path through this block return or fail?"""
    if not body:
        return False
    last = body[-1]
    if last["do"] in ("return", "fail", "break", "continue", "hole"):
        return True
    if last["do"] == "while":
        return last["cond"] == "true" and not leaves(last["body"])
    inner = blocks(last).values()
    return last["do"] in ("if", "match", "perform") and bool(inner) and all(map(ends, inner))


def leaves(body: list[Stmt]) -> bool:
    """Is there a `break` in this block that leaves the loop around it?"""
    return any(
        s["do"] == "break" or s["do"] not in ("while", "for") and any(map(leaves, blocks(s).values())) for s in body
    )


class Compiler:
    def __init__(self, program: Program) -> None:
        self.p = program
        for kind in KINDS:
            program.setdefault(kind, {})
        self.holes: dict[str, Hole] = {}
        self.shift = 0  #: where the expression being checked starts in its template
        self.problems: list[Problem] = []
        self.facts: dict[str, Facts] = {}
        self.uses: list[Use] = []
        self.here, self.line = "", None
        self.now = Facts()
        self.at: tuple[Any, Any] = ({}, "")
        self.temps = self.loops = 0
        self.source = self.run()

    # -- reporting
    def problem(self, message: str) -> None:
        self.problems.append(Problem(self.here, message, self.line))

    def bad(self, message: str) -> _Bad:
        self.problem(message)
        return _Bad()

    def skipped(self) -> None:
        """Something was left out of the output. That is only right if its cause was reported."""
        if not self.problems:
            self.problem("this could not be checked")

    @staticmethod
    def hint(name: str, options: Iterable[str]) -> str:
        options = list(options)
        close = difflib.get_close_matches(name, options, 1)
        return f"; did you mean {close[0]!r}?" if close else f" (known: {', '.join(options) or 'none'})"

    def use(self, entity: tuple[str, ...], holder: Any = None, key: Any = None, pos: int | None = None) -> None:
        if holder is None:
            holder, key = self.at
        inside = pos is not None and pos >= 0
        self.uses.append(Use(entity, self.here, holder, key, pos + self.shift if inside else pos))

    def member(self, owner: str, name: str, options: Iterable[str], what: str) -> None:
        if name not in options:
            raise self.bad(f"{owner} has no {what} {name!r}" + self.hint(name, options))

    # -- types
    def type(self, holder: Any, key: Any) -> Type:
        """Check a declared type and return it."""
        for match in re.finditer(r"(ref )?\b([A-Za-z_]\w*)", holder[key]):
            ref, name = match.groups()
            if name == "ref" or (name in SCALARS and not ref):
                continue
            kinds = ("tables",) if ref else ("records", "enums")
            if any(name in self.p[k] for k in kinds):
                self.use((name,), holder, key, match.start(2))
            elif name in self.p["tables"]:
                self.problem(f"{name} is a table: write `ref {name}` for a reference to one of its rows")
                return ANY
            else:
                known = [n for k in kinds for n in self.p[k]] + ([] if ref else list(SCALARS))
                self.problem(f"unknown {'table' if ref else 'type'} {name!r}" + self.hint(name, known))
                return ANY
        return parse_type(holder[key])

    def known(self, text: str) -> Type:
        """The type written in another declaration. If that one is wrong it has been reported there."""

        def check(t: Any) -> None:
            if t[0] == "ref" and t[1] not in self.p["tables"]:
                raise _Bad
            if t[0] == "named" and t[1] not in self.p["records"] and t[1] not in self.p["enums"]:
                raise _Bad
            for part in t[1:]:
                if isinstance(part, tuple):
                    check(part)

        type_ = parse_type(text)
        check(type_)
        return type_

    def typed(self, holder: Any, key: Any, want: Type | None, scope: Scope) -> tuple[Type, str]:
        """Check the expression `holder[key]`; return its type and its Python."""
        self.at, text = (holder, key), holder[key]
        try:
            node = parse_expr(text)
        except Exception as exc:
            raise self.bad(f"in `{text}`: {getattr(exc, 'message', exc)}") from None
        got, code = self.expr(node, scope, want)
        if want and not fits(got, want):
            raise self.bad(f"`{text}` is {show_type(got)}, but {show_type(want)} is needed" + self.unwrap(got, want))
        return got, code

    @staticmethod
    def unwrap(got: Type, want: Type | None = None) -> str:
        if got[0] == "opt" and (want is None or fits(got[1], want)):
            return "; it may be none, so use `?? default`, `let x = ... else error_code`, or `match`"
        return ""

    # -- expressions
    def expr(self, node: Expr, scope: Scope, want: Type | None = None) -> tuple[Type, str]:
        return getattr(self, f"x_{node[0]}")(node, scope, want)

    def boolean(self, node: Expr, scope: Scope) -> str:
        type_, code = self.expr(node, scope, BOOL)
        if type_ != BOOL:
            raise self.bad(f"a condition is needed, not {show_type(type_)}" + self.unwrap(type_, BOOL))
        return code

    def x_int(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        return INT, str(node[1])

    def x_text(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        return TEXT, repr(node[1])

    def x_bool(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        return BOOL, repr(node[1])

    def open(self, name: str, type_: Type | None, scope: Scope) -> str:
        if self.owner in self.p["invariants"] or self.owner in self.p["laws"] or not self.in_body:
            raise self.bad(f"?{name}: only the body of a routine can be left open, not a rule or a default")
        if name in self.holes:
            raise self.bad(f"?{name} is used twice; every open decision needs its own name")
        self.holes[name] = Hole(self.here, type_, {n: t for n, t in scope.items() if t != ANY})
        self.now.holes.add(name)
        return f"db.hole({name!r}, {{{', '.join(f'{n!r}: {pyname(n)}' for n in self.holes[name].scope)}}})"

    def x_hole(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        if want is None or ANY in walk_type(want) or NONE in walk_type(want):
            raise self.bad(f"say what type ?{node[1]} has: `let x: <type> = ?{node[1]}`")
        return want, self.open(node[1], want, scope)

    def x_none(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        return NONE, "None"

    def variant(self, name: str, want: Type | None) -> str | None:
        """The enum that a bare variant name belongs to."""
        homes = [e for e, decl in self.p["enums"].items() if name in decl["variants"]]
        wanted = want[1] if want and want[0] == "opt" else want
        if wanted and wanted[0] == "named" and wanted[1] in self.p["enums"]:
            if wanted[1] in homes:
                return wanted[1]
            if not homes:
                self.member(wanted[1], name, self.p["enums"][wanted[1]]["variants"], "variant")
        if len(homes) > 1:
            raise self.bad(f"{name!r} could be a variant of {' or '.join(homes)}")
        return homes[0] if homes else None

    def x_name(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        _, name, pos = node
        if name in scope:
            self.use((self.owner, name), pos=pos)
            if scope[name] == ANY:  # its declaration had a problem, or it goes through `[]`
                if not self.problems:
                    self.problem(f"the type of {name} is not known here; give what it comes from a type")
                raise _Bad
            return scope[name], pyname(name)
        if name in self.p["tables"]:
            self.use((name,), pos=pos)
            self.now.reads.add(f"{name}.*")
            return ("list", ("ref", name)), f"db.rows({name!r})"
        if name in self.p["effects"]:
            self.use((name,), pos=pos)
            self.now.reads.add(name)
            return ("list", ("call", name)), f"db.applied({name!r})"
        if enum := self.variant(name, want):
            self.use((enum, name), pos=pos)
            if self.p["enums"][enum]["variants"][name]:
                raise self.bad(f"{name} has fields: write {name}(...)")
            return ("named", enum), repr(name)
        if name in self.p["functions"]:
            raise self.bad(f"{name} is a function: write {name}(...)")
        raise self.bad(f"unknown name {name!r}" + self.hint(name, [*scope, *self.p["tables"], *self.p["effects"]]))

    def x_field(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        _, base, name, pos = node
        type_, code = self.expr(base, scope)
        kind = type_[0]
        if kind == "ref":
            fields = self.p["tables"][type_[1]]["fields"]
            self.member(type_[1], name, fields, "field")
            self.now.reads.add(f"{type_[1]}.{name}")
            result, code = self.known(fields[name]["type"]), f"db.read({type_[1]!r}, {code}, {name!r})"
        elif kind == "call":
            params = self.p["effects"][type_[1]]["params"]
            self.member(type_[1], name, params, "parameter")
            result, code = self.known(params[name]), f"{code}[{name!r}]"
        elif kind == "named" and type_[1] in self.p["records"]:
            fields = self.p["records"][type_[1]]["fields"]
            self.member(type_[1], name, fields, "field")
            result, code = self.known(fields[name]), f"{code}[{[*fields].index(name)}]"
        else:
            raise self.bad(f"`.{name}`: {show_type(type_)} has no fields" + self.unwrap(type_))
        self.use((type_[1], name), pos=pos)
        return result, code

    def x_index(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        type_, code = self.expr(node[1], scope)
        kind = type_[0]
        if kind not in ("list", "map", "text"):
            raise self.bad(f"cannot index {show_type(type_)}" + self.unwrap(type_))
        key_type, key = self.expr(node[2], scope, type_[1] if kind == "map" else INT)
        if not fits(key_type, type_[1] if kind == "map" else INT):
            raise self.bad(f"{show_type(type_)} cannot be indexed by {show_type(key_type)}")
        item = type_[2] if kind == "map" else type_[1] if kind == "list" else TEXT
        return (item if item[0] == "opt" else ("opt", item)), f"at({code}, {key})"

    def x_call(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        _, name, args, pos = node
        if name in self.p["functions"]:
            decl = self.p["functions"][name]
            self.use((name,), pos=pos)
            self.now.calls.add(name)
            wants = [self.known(t) for t in decl["params"].values()]
            result, head = self.known(decl.get("returns", "bool")), f"f_{name}(db, "
        elif name in BUILTINS:
            wants, result, _ = BUILTINS[name]
            head = f"B[{name!r}]("
        elif name in self.p["operations"]:
            raise self.bad(f"{name} is an operation: write `call {name}(...)` as a statement, not in an expression")
        elif enum := self.variant(name, want):
            self.use((enum, name), pos=pos)
            wants = [self.known(t) for t in self.p["enums"][enum]["variants"][name].values()]
            result, head = ("named", enum), f"S['{enum}.{name}']("
        else:
            raise self.bad(f"unknown function {name!r}" + self.hint(name, [*self.p["functions"], *BUILTINS]))
        if len(args) != len(wants):
            raise self.bad(f"{name} takes {len(wants)} argument{'s' * (len(wants) != 1)}, not {len(args)}")
        got = [self.expr(arg, scope, None if t == ANY else t) for arg, t in zip(args, wants)]
        for i, ((type_, _), t) in enumerate(zip(got, wants), 1):
            if not fits(type_, t):
                raise self.bad(f"{name}: argument {i} is {show_type(type_)}, not {show_type(t)}" + self.unwrap(type_, t))
        if callable(result):
            result = result([t for t, _ in got])
        if name == "len" and got[0][0][0] not in ("list", "map", "text"):
            raise self.bad(f"len needs a list, map or text, not {show_type(got[0][0])}")
        if name == "slice" and got[0][0][0] not in ("list", "text"):
            raise self.bad(f"slice needs a list or text, not {show_type(got[0][0])}" + self.unwrap(got[0][0]))
        if name == "str" and not self.plain(got[0][0]):
            raise self.bad(f"str needs an int, text, bool, reference or plain enum, not {show_type(got[0][0])}" + self.unwrap(got[0][0]))
        if None in result:
            raise self.bad(f"{name}: the key or value does not fit {show_type(got[0][0])}" + self.unwrap(got[0][0]))
        self.now.partial |= name == "put" and result[0] == "list"
        return result, head + ", ".join(code for _, code in got) + ")"

    def plain(self, type_: Type) -> bool:
        """Is the value one word or number, so that it has an obvious text?"""
        enum = self.p["enums"].get(type_[1]) if type_[0] == "named" else None
        return type_[0] in ("int", "text", "bool", "ref") or bool(enum) and not any(enum["variants"].values())

    def x_record(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        _, name, pairs, pos = node
        if name not in self.p["records"]:
            extra = "; use `insert` for a table row" if name in self.p["tables"] else ""
            raise self.bad(f"unknown record {name!r}{extra or self.hint(name, self.p['records'])}")
        self.use((name,), pos=pos)
        fields, codes = self.p["records"][name]["fields"], {}
        for key, value, key_pos in pairs:
            self.member(name, key, fields, "field")
            self.use((name, key), pos=key_pos)
            need = self.known(fields[key])
            type_, code = self.expr(value, scope, need)
            if not fits(type_, need):
                raise self.bad(f"{name}.{key} is {show_type(need)}, not {show_type(type_)}" + self.unwrap(type_, need))
            codes[key] = code
        if missing := set(fields) - {k for k, _, _ in pairs}:
            raise self.bad(f"{name} needs {', '.join(sorted(missing))}")
        if list(codes) == list(fields):
            return ("named", name), f"S[{name!r}]({', '.join(codes.values())})"
        return ("named", name), f"S[{name!r}](**{{{', '.join(f'{k!r}: {code}' for k, code in codes.items())}}})"  # evaluated as written

    def common(self, nodes: Iterable[Expr], scope: Scope, want: Type | None, what: str) -> tuple[Type, list[str]]:
        """Check several expressions that must agree on one type."""
        type_, codes = ANY, []
        for node in nodes:
            got, code = self.expr(node, scope, want or (None if type_ == ANY else type_))
            joined = got if type_ == ANY else join(type_, got)
            if joined is None:
                raise self.bad(f"{what} differ: {show_type(type_)} and {show_type(got)}")
            type_, codes = joined, [*codes, code]
        return type_, codes

    def x_list(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        item = want[1] if want and want[0] == "list" else None
        type_, codes = self.common(node[1], scope, item, "list items")
        return ("list", type_), f"({''.join(f'{c}, ' for c in codes)})"

    def x_map(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        want_key, want_value = want[1:] if want and want[0] == "map" else (None, None)
        key, keys = self.common([k for k, _ in node[1]], scope, want_key, "map keys")
        value, values = self.common([v for _, v in node[1]], scope, want_value, "map values")
        return ("map", key, value), f"Map({{{', '.join(f'{k}: {v}' for k, v in zip(keys, values))}}})"

    def x_not(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        return BOOL, f"(not {self.boolean(node[1], scope)})"

    def x_neg(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        type_, code = self.expr(node[1], scope)
        if type_ != INT:
            raise self.bad(f"cannot negate {show_type(type_)}")
        return INT, f"(-{code})"

    def x_or_else(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        type_, code = self.expr(node[1], scope, want)
        if type_[0] != "opt":
            raise self.bad(f"`??` needs a value that may be none, not {show_type(type_)}")
        other, fallback = self.expr(node[2], scope, type_[1])
        if (joined := join(type_[1], other)) is None:
            raise self.bad(f"`??` gives {show_type(type_[1])} or {show_type(other)}")
        return joined, f"or_else({code}, lambda: {fallback})"

    def x_if(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        cond = self.boolean(node[1], scope)
        type_, (yes, no) = self.common(node[2:], scope, want, "the two results")
        return type_, f"({yes} if {cond} else {no})"

    def x_in(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        if node[2][0] == "list":  # x in [a, b]: the items take x's type
            item, code = self.expr(node[1], scope)
            holder, source = self.expr(node[2], scope, ("list", item))
        else:
            holder, source = self.expr(node[2], scope)
            item, code = self.expr(node[1], scope, holder[1] if holder[0] in ("list", "map") else None)
        if holder[0] not in ("list", "map") or not join(item, holder[1]):
            hint = "; use contains(text, part)" if holder == TEXT else ""
            raise self.bad(f"cannot look for {show_type(item)} in {show_type(holder)}{hint}")
        return BOOL, f"({code} in {source})"

    def x_bin(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        _, op, a, b = node
        if op in ("and", "or", "implies"):
            left, right = self.boolean(a, scope), self.boolean(b, scope)
            return BOOL, f"(not {left} or {right})" if op == "implies" else f"({left} {op} {right})"
        if a[0] == "hole" or (a[0] == "name" and a[1] not in scope):  # its type may come from the other side
            right_type, right = self.expr(b, scope)
            left_type, left = self.expr(a, scope, right_type)
        else:
            left_type, left = self.expr(a, scope)
            right_type, right = self.expr(b, scope, left_type)
        both = join(left_type, right_type)
        shown = f"{show_type(left_type)} and {show_type(right_type)}"
        maybe = self.unwrap(left_type) or self.unwrap(right_type)
        if op in ("==", "!="):
            if both is None:
                raise self.bad(f"cannot compare {shown}")
            return BOOL, f"({left} {op} {right})"
        if op in ("<", "<=", ">", ">="):
            if both not in (INT, TEXT):
                raise self.bad(f"{op} needs two numbers or two texts, not {shown}{maybe}")
            return BOOL, f"({left} {op} {right})"
        if op == "+" and both and both[0] in ("text", "list"):
            return both, f"({left} + {right})"
        if both != INT:
            hint = "; use str(...)" if op == "+" and TEXT in (left_type, right_type) and not maybe else ""
            raise self.bad(f"{op} does not work on {shown}{maybe}{hint}")
        if op in "/%":
            self.now.partial |= b[0] != "int" or b[1] == 0
        return INT, f"({left} {'//' if op == '/' else op} {right})"

    def bind(self, scope: Scope, name: str, type_: Type) -> Scope:
        if name in scope:
            raise self.bad(f"{name!r} is already in use here; choose another name")
        self.vars.discard(name)  # an earlier block may have had a `var` of this name
        return {**scope, name: type_}

    def each(self, var: str, source: Expr, cond: Expr | None, scope: Scope) -> tuple[Scope, Type, str]:
        """`for var in source [if cond]` as Python, and the scope inside it."""
        type_, code = self.expr(source, scope)
        if type_[0] != "list":
            hint = "; use keys(m) or values(m)" if type_[0] == "map" else self.unwrap(type_)
            raise self.bad(f"cannot go through {show_type(type_)}{hint}")
        inner = self.bind(scope, var, type_[1])
        return inner, type_[1], f"for {pyname(var)} in {code}" + (f" if {self.boolean(cond, inner)}" if cond else "")

    def x_all(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        inner, _, loop = self.each(node[1], node[2], None, scope)
        return BOOL, f"all({self.boolean(node[3], inner)} {loop})"

    def x_each(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        _, value, var, source, cond, keys = node
        inner, _, loop = self.each(var, source, cond, scope)
        type_, code = self.expr(value, inner, want[1] if want and want[0] == "list" else None)
        name = pyname(var)
        for key, desc in reversed(keys):  # sorting is stable, so the first key goes last
            key_type, by = self.expr(key, inner)
            if key_type not in (INT, TEXT, BOOL):
                raise self.bad(f"cannot sort by {show_type(key_type)}" + self.unwrap(key_type))
            loop = f"for {name} in sorted(({name} {loop}), key=lambda {name}: {by}, reverse={desc})"
        return ("list", type_), f"tuple({code} {loop})"

    def x_map_each(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        _, key, value, var, source, cond = node
        inner, _, loop = self.each(var, source, cond, scope)
        key_type, key_code = self.expr(key, inner)
        value_type, value_code = self.expr(value, inner)
        return ("map", key_type, value_type), f"Map(({key_code}, {value_code}) {loop})"

    def aggregate(self, node: Expr, scope: Scope, want: Type | None) -> tuple[Type, str]:
        kind, var, source, cond, value = node
        inner, item, loop = self.each(var, source, cond, scope)
        name = pyname(var)
        if kind == "count":
            return INT, f"sum(1 {loop})"
        if kind == "any":
            return BOOL, f"any(True {loop})"
        if kind == "find":
            if item[0] == "call":
                raise self.bad("find works on lists and tables; use any, count or sum for effects")
            return ("opt", item), f"next(({name} {loop}), None)"
        type_, code = self.expr(value, inner)
        if type_ not in ((INT,) if kind == "sum" else (INT, TEXT)):
            raise self.bad(f"cannot take the {kind} of {show_type(type_)}" + self.unwrap(type_))
        if kind == "sum":
            return INT, f"sum({code} {loop})"
        return ("opt", type_), f"{kind}(({code} {loop}), default=None)"

    x_count = x_any = x_find = x_sum = x_min = x_max = aggregate

    # -- statements
    def block(self, body: list[Stmt], scope: Scope) -> list[str]:
        """Python for a block, indented one level."""
        out: list[str] = []
        scope = dict(scope)
        for i, stmt in enumerate(body):
            self.here, self.line = f"{self.owner}/{stmt.get('id', '?')}", stmt.get("line")
            try:
                out += [f"    {line}" for line in getattr(self, f"s_{stmt['do']}")(stmt, scope)]
            except _Bad:  # go on, so that one edit gets all its problems at once
                self.skipped()
                if stmt.get("name") and stmt["do"] != "for":
                    scope.setdefault(stmt["name"], ANY)
            if ends([stmt]) and i + 1 < len(body):
                self.here = f"{self.owner}/{body[i + 1].get('id', '?')}"
                self.problem("this can never run: every path before it leaves")
                break
        return out or ["    pass"]

    def declare(self, stmt: Stmt, scope: Scope, type_: Type) -> str:
        if not stmt.get("name"):
            return ""
        if stmt["name"] in RESERVED:
            raise self.bad(f"{stmt['name']!r} is a reserved word")
        scope.update(self.bind(scope, stmt["name"], type_))
        self.use((self.owner, stmt["name"]), stmt, "name")
        return f"{pyname(stmt['name'])} = "

    def s_let(self, stmt: Stmt, scope: Scope) -> list[str]:
        want = self.type(stmt, "type") if "type" in stmt else None
        code_ = stmt.get("else")
        type_, code = self.typed(stmt, "value", ("opt", want) if want and code_ else want, scope)
        if code_:
            if type_[0] != "opt":
                raise self.bad(f"`else {code_}` needs a value that may be none, not {show_type(type_)}")
            type_ = type_[1]
        type_ = want or type_
        if ANY in walk_type(type_) or NONE in walk_type(type_):
            raise self.bad(f"say what type this is: {stmt['do']} {stmt['name']}: <type> = {stmt['value']}")
        lines = [self.declare(stmt, scope, type_) + code]
        if stmt["do"] == "var":
            self.vars.add(stmt["name"])
        if code_:
            self.now.fails.add(code_)
            lines += [f"if {pyname(stmt['name'])} is None:", f"    raise Fail({code_!r})"]
        return lines

    s_var = s_let

    def s_assign(self, stmt: Stmt, scope: Scope) -> list[str]:
        name = stmt["name"]
        if name not in scope:
            raise self.bad(f"unknown variable {name!r}; declare it first with `var {name} = ...`")
        if name not in self.vars:
            raise self.bad(f"{name} cannot change: declare it with `var` instead of `let`")
        self.use((self.owner, name), stmt, "name")
        return [f"{pyname(name)} = {self.typed(stmt, 'value', scope[name], scope)[1]}"]

    def changes(self, what: str) -> None:
        if self.owner in self.p["functions"]:
            raise self.bad(f"a fn only computes: it cannot {what}. Use an operation")

    def s_insert(self, stmt: Stmt, scope: Scope) -> list[str]:
        self.changes("insert rows")
        table, values = stmt["table"], stmt["values"]
        if table not in self.p["tables"]:
            raise self.bad(f"unknown table {table!r}" + self.hint(table, self.p["tables"]))
        self.use((table,), stmt, "table")
        fields = self.p["tables"][table]["fields"]
        args = []
        for name in list(values):
            self.member(table, name, fields, "field")
            self.use((table, name), values, name, -1)
            args.append(f"{name!r}: {self.typed(values, name, self.known(fields[name]['type']), scope)[1]}")
        if missing := [n for n, f in fields.items() if n not in values and "default" not in f]:
            raise self.bad(f"insert into {table} needs {', '.join(missing)}")
        self.now.writes |= {f"{table}.*", *(f"{table}.{n}" for n in fields)}
        return [f"{self.declare(stmt, scope, ('ref', table))}db.insert({table!r}, **{{{', '.join(args)}}})"]

    def s_set(self, stmt: Stmt, scope: Scope) -> list[str]:
        self.changes("change rows")
        type_, row = self.typed(stmt, "row", None, scope)
        if type_[0] != "ref":
            why = "records do not change; build a new one" if type_[0] == "named" else "only a table row's field can be set"
            raise self.bad(f"`{stmt['row']}` is {show_type(type_)}: {why}" + self.unwrap(type_))
        table, name = type_[1], stmt["field"]
        fields = self.p["tables"][table]["fields"]
        self.member(table, name, fields, "field")
        self.use((table, name), stmt, "field")
        _, value = self.typed(stmt, "value", self.known(fields[name]["type"]), scope)
        self.now.writes.add(f"{table}.{name}")
        return [f"db.write({table!r}, {row}, {name!r}, {value})"]

    def arguments(self, stmt: Stmt, owner: str, params: dict[str, str], scope: Scope) -> str:
        given, codes = stmt["args"], {}
        for name in given:
            self.member(owner, name, params, "parameter")
            self.use((owner, name), given, name, -1)
        if missing := [n for n in params if n not in given]:
            raise self.bad(f"{owner} needs {', '.join(missing)}")
        for name in given:  # evaluated in the order they are written
            codes[name] = self.typed(given, name, self.known(params[name]), scope)[1]
        if stmt["do"] == "perform":
            return ", ".join(f"{name!r}: {code}" for name, code in codes.items())
        return ", ".join(codes.values() if list(codes) == list(params) else (f"{pyname(n)}={code}" for n, code in codes.items()))

    def s_call(self, stmt: Stmt, scope: Scope) -> list[str]:
        self.changes("run an operation")
        name = stmt["op"]
        op = self.p["operations"].get(name)
        if op is None:
            extra = f"; {name} is a fn, so write {name}(...)" if name in self.p["functions"] else ""
            raise self.bad(f"unknown operation {name!r}{extra or self.hint(name, self.p['operations'])}")
        self.use((name,), stmt, "op")
        self.now.calls.add(name)
        args = self.arguments(stmt, name, op["params"], scope)
        if stmt.get("name") and "returns" not in op:
            raise self.bad(f"{name} does not return a value")
        var = self.declare(stmt, scope, self.known(op["returns"])) if stmt.get("name") else ""
        return [f"{var}f_{name}(db{', ' if args else ''}{args})"]

    def s_require(self, stmt: Stmt, scope: Scope) -> list[str]:
        self.now.fails.add(stmt["else"])
        return [f"if not {self.typed(stmt, 'cond', BOOL, scope)[1]}:", f"    raise Fail({stmt['else']!r})"]

    def s_return(self, stmt: Stmt, scope: Scope) -> list[str]:
        returns = self.p["functions"].get(self.owner, self.p["operations"].get(self.owner, {})).get("returns")
        if "value" not in stmt:
            if returns:
                self.problem(f"{self.owner} must return {returns}")
            return ["return None"]
        if not returns:
            raise self.bad(f"declare what {self.owner} returns: `-> <type>` after its parameters")
        return [f"return {self.typed(stmt, 'value', self.known(returns), scope)[1]}"]

    def s_hole(self, stmt: Stmt, scope: Scope) -> list[str]:
        return [self.open(stmt["name"], None, scope)]

    def template(self, stmt: Stmt, key: str, scope: Scope) -> str:
        """Python for a text with `$name` and `$(expression)` in it."""
        try:
            parts = splices(stmt[key])
        except Exception as exc:
            raise self.bad(f"in emitted code: {getattr(exc, 'message', exc)}") from None
        codes = []
        for part in parts:
            if isinstance(part, str):
                codes.append(repr(part))
                continue
            node, self.shift = part
            self.at = (stmt, key)
            try:
                type_, code = self.expr(node, scope)
            finally:
                self.shift = 0
            if type_ not in (TEXT, INT, BOOL):
                raise self.bad(f"emitted code can only take a text, a number or a truth value, not {show_type(type_)}")
            codes.append(f"B['str']({code})")
        return " + ".join(codes)

    def s_emit(self, stmt: Stmt, scope: Scope) -> list[str]:
        self.changes("emit edits")
        if "Edit" not in self.p["tables"]:
            raise self.bad("`emit` is for idioms, which live in library.ifl")
        self.now.writes |= {"Edit.*", "Edit.head", "Edit.code"}
        code = self.template(stmt, "text", scope) if "text" in stmt else "''"
        return [f"db.insert('Edit', head={self.template(stmt, 'head', scope)}, code={code})"]

    def s_fail(self, stmt: Stmt, scope: Scope) -> list[str]:
        self.now.fails.add(stmt["code"])
        return [f"raise Fail({stmt['code']!r})"]

    def s_if(self, stmt: Stmt, scope: Scope) -> list[str]:
        lines = [f"if {self.typed(stmt, 'cond', BOOL, scope)[1]}:", *self.block(stmt["then"], scope)]
        return lines + (["else:", *self.block(stmt["else"], scope)] if stmt["else"] else [])

    def s_while(self, stmt: Stmt, scope: Scope) -> list[str]:
        cond = self.typed(stmt, "cond", BOOL, scope)[1]
        return [f"while {cond}:", "    db.tick()", *self.loop(stmt, scope)]

    def loop(self, stmt: Stmt, scope: Scope) -> list[str]:
        self.loops += 1
        body = self.block(stmt["body"], scope)
        self.loops -= 1
        return body

    def s_break(self, stmt: Stmt, scope: Scope) -> list[str]:
        if not self.loops:
            raise self.bad(f"`{stmt['do']}` is only possible inside `for` or `while`")
        return [stmt["do"]]

    s_continue = s_break

    def s_for(self, stmt: Stmt, scope: Scope) -> list[str]:
        type_, source = self.typed(stmt, "source", None, scope)
        if type_[0] != "list":
            hint = "; use keys(m) or values(m)" if type_[0] == "map" else self.unwrap(type_)
            raise self.bad(f"cannot go through {show_type(type_)}{hint}")
        inner = dict(scope)
        name = self.declare(stmt, inner, type_[1])[:-3]
        if "where" in stmt:
            source = f"tuple({name} for {name} in {source} if {self.typed(stmt, 'where', BOOL, inner)[1]})"
        return [f"for {name} in {source}:", *self.loop(stmt, inner)]

    def cases(self, stmt: Stmt, names: dict[str, list[Type]], what: str, scope: Scope, test: Any) -> list[str]:
        """An if-chain with one branch for each of `names`, all required."""
        lines, here, seen, temp = [], self.here, [], f"m{self.temps}"
        for case in stmt["cases"]:
            self.here, name, binds = here, case["case"], case.get("binds", [])
            if name == "else" and stmt["do"] == "match":  # the parser sees to it that it is the last one
                if set(names) <= set(seen):
                    self.problem(f"`else` can never run: every case of {what} is written out")
                lines += ["else:" if lines else "if True:", *self.block(case["body"], scope)]
                seen = list(names)
                continue
            if name not in names or name in seen:
                self.problem(f"{what} has no other {name!r}" + ("" if name in seen else self.hint(name, names)))
                continue
            seen.append(name)
            if len(binds) != len(names[name]):
                self.problem(f"{name} holds {len(names[name])} value(s), not {len(binds)}")
                continue
            inner, unpack = dict(scope), []
            for i, (bound, type_) in enumerate(zip(binds, names[name])):
                inner.update(self.bind(inner, bound, type_))
                self.use((self.owner, bound), binds, i)
                unpack.append(f"    {pyname(bound)} = {temp if name == 'some' else f'{temp}[{i}]'}")
            lines += [f"{'elif' if lines else 'if'} {test(temp, name)}:", *unpack, *self.block(case["body"], inner)]
        self.here = here
        if missing := [n for n in names if n not in seen]:
            self.problem(f"{what} can also be {', '.join(missing)}; say what happens then")
        return lines

    def s_match(self, stmt: Stmt, scope: Scope) -> list[str]:
        type_, code = self.typed(stmt, "value", None, scope)
        self.temps += 1
        first = f"m{self.temps} = {code}"
        if type_[0] == "opt":
            test = {"some": "{} is not None", "none": "{} is None"}
            options = {"some": [type_[1]], "none": []}
            return [first, *self.cases(stmt, options, stmt["value"], scope, lambda m, n: test[n].format(m))]
        if type_[0] != "named" or type_[1] not in self.p["enums"]:
            raise self.bad(f"match needs an enum or a value that may be none, not {show_type(type_)}")
        variants = {v: [self.known(t) for t in f.values()] for v, f in self.p["enums"][type_[1]]["variants"].items()}
        for case in stmt["cases"]:
            if case["case"] != "else":
                self.use((type_[1], case["case"]), case, "case")
        return [first, *self.cases(stmt, variants, type_[1], scope, lambda m, n: f"variant({m}) == {n!r}")]

    def s_perform(self, stmt: Stmt, scope: Scope) -> list[str]:
        self.changes("perform effects")
        name = stmt["effect"]
        effect = self.p["effects"].get(name)
        if effect is None:
            raise self.bad(f"unknown effect {name!r}" + self.hint(name, self.p["effects"]))
        self.use((name,), stmt, "effect")
        self.now.effects.add(name)
        self.now.writes.add(name)
        args = self.arguments(stmt, name, effect["params"], scope)
        for case in stmt["cases"]:
            self.use((name, case["case"]), case, "case")
        self.temps += 1
        first = f"m{self.temps} = db.perform({name!r}, **{{{args}}})"
        outcomes: dict[str, list[Type]] = {o: [] for o in [*effect["outcomes"], "unknown"]}
        return [first, *self.cases(stmt, outcomes, name, scope, lambda m, n: f"{m} == {n!r}")]

    # -- declarations
    def run(self) -> str:
        p, out = self.p, []
        taken: set[str] = set()
        for kind in KINDS:
            for name, decl in p[kind].items():
                self.here, self.line = name, decl.get("line")
                if name in taken:
                    self.problem(f"{name} is declared twice")
                if name in BUILTINS or name in RESERVED:
                    self.problem(f"{name!r} is built in; choose another name")
                taken.add(name)
                self.use((name,), p[kind], name, -1)
        out += [self.schema(), self.tables(), self.effects()]
        out += [self.routine(kind, name) for kind in ("functions", "operations") for name in p[kind]]
        checks = []
        for name, decl in p["invariants"].items():
            self.enter(name, decl)
            try:
                checks.append(f"    {name!r}: lambda db: {self.typed(decl, 'expr', BOOL, {})[1]},\n")
            except _Bad:
                self.skipped()
        laws = [self.law(name, decl) for name, decl in p["laws"].items()]
        self.close_facts()
        for name, decl in p["laws"].items():
            self.here, self.line = name, decl.get("line")
            if reads := self.facts[name].reads:
                self.problem(f"a law is about functions of their arguments, but this one reads {', '.join(sorted(reads))}")
        for name, decl in p["operations"].items():
            self.here, self.line = name, decl.get("line")
            can, does = set(decl.get("can", [])), self.facts[name].effects
            for effect in sorted(does - can):
                self.problem(f"can {effect} (directly or through a call), so its header must say `can {effect}`")
            for effect in sorted(can - does) if not self.facts[name].holes else ():
                self.problem(f"says `can {effect}` but never does")
        listing = "\n".join(
            f"{kind.upper()} = {{{', '.join(f'{n!r}: f_{n}' for n, d in p[kind].items() if not d.get('internal'))}}}"
            for kind in ("functions", "operations")
        )
        out.append(f"INVARIANTS = {{\n{''.join(checks)}}}\nLAWS = {{\n{''.join(laws)}}}\n{listing}\n")
        return "\n".join(out)

    def enter(self, name: str, decl: dict[str, Any]) -> None:
        self.owner = self.here = name
        self.line = decl.get("line")
        self.now = self.facts[name] = Facts()
        self.vars: set[str] = set()
        self.in_body = "body" in decl

    def law(self, name: str, decl: dict[str, Any]) -> str:
        """Every argument that satisfies `where` must satisfy the law."""
        self.enter(name, decl)
        scope: Scope = {}
        for param in decl["params"]:
            scope[param] = self.type(decl["params"], param)
            self.use((name, param), decl["params"], param, -1)
            if any(t[0] == "ref" for t in walk_type(scope[param])):
                self.problem("a law is about plain values, so it cannot take a reference to a row")
        try:
            where = self.typed(decl, "where", BOOL, scope)[1] if "where" in decl else "True"
            holds = self.typed(decl, "expr", BOOL, scope)[1]
        except _Bad:
            self.skipped()
            return ""
        args = "".join(f", {pyname(p)}" for p in decl["params"])
        return f"    {name!r}: ({decl['params']!r}, lambda db{args}: {where}, lambda db{args}: {holds}),\n"

    def schema(self) -> str:
        records, enums = {}, {}
        for name, decl in self.p["records"].items():
            self.enter(name, decl)
            for f in decl["fields"]:
                self.type(decl["fields"], f)
                self.use((name, f), decl["fields"], f, -1)
            records[name] = decl["fields"]
        for name, decl in self.p["enums"].items():
            self.enter(name, decl)
            for v, fields in decl["variants"].items():
                self.use((name, v), decl["variants"], v, -1)
                for f in fields:
                    self.type(fields, f)
            enums[name] = decl["variants"]
        return (
            '"""Generated from an IntentFlow program. Edit the program, not this file."""\n\n'
            "from ifl.values import BUILTINS, Map, Schema, at, or_else, variant\n"
            "from ifl.world import Fail, Violation\n\n"
            f"SCHEMA = Schema({records!r}, {enums!r})\nS = SCHEMA.shapes\n"
            "B = {name: entry[2] for name, entry in BUILTINS.items()}\n"
        )

    def tables(self) -> str:
        tables, flows = [], []
        for table, decl in self.p["tables"].items():
            self.enter(table, decl)
            fields = []
            for name, spec in decl["fields"].items():
                self.use((table, name), decl["fields"], name, -1)
                type_, default = self.type(spec, "type"), "..."
                if "default" in spec:
                    try:
                        default = self.typed(spec, "default", type_, {})[1]
                    except _Bad:
                        self.skipped()
                fields.append(f"{name!r}: ({spec['type']!r}, {default})")
            if self.now.calls:
                self.problem(f"table defaults cannot call functions: {', '.join(sorted(self.now.calls))}")
            if self.now.reads:
                self.problem(f"table defaults cannot read state: {', '.join(sorted(self.now.reads))}")
            tables.append(f"    {table!r}: {{{', '.join(fields)}}},\n")
            for name in decl.get("flows", {}):
                pairs = decl["flows"][name]
                enum = decl["fields"].get(name, {}).get("type")
                if enum not in self.p["enums"]:
                    self.problem(f"flow {name}: not an enum field of {table}")
                    continue
                self.use((table, name), decl["flows"], name, -1)
                for pair in pairs:
                    for i, value in enumerate(pair):
                        try:
                            self.member(enum, value, self.p["enums"][enum]["variants"], "variant")
                        except _Bad:
                            pass
                        self.use((enum, value), pair, i)
                flows.append(f"    ({table!r}, {name!r}): {[tuple(pair) for pair in pairs]!r},\n")
        return f"TABLES = {{\n{''.join(tables)}}}\nFLOWS = {{\n{''.join(flows)}}}"

    def effects(self) -> str:
        lines = []
        for name, decl in self.p["effects"].items():
            self.enter(name, decl)
            for param in decl["params"]:
                self.type(decl["params"], param)
                self.use((name, param), decl["params"], param, -1)
            for i, outcome in enumerate(decl["outcomes"]):
                self.use((name, outcome), decl["outcomes"], i)
            if "ok" not in decl["outcomes"] or "unknown" in decl["outcomes"]:
                self.problem("outcomes must include ok, and not unknown, which is always possible")
            lines.append(f"    {name!r}: ({decl['params']!r}, {tuple(decl['outcomes'])!r}),\n")
        return f"EFFECTS = {{\n{''.join(lines)}}}\n"

    def routine(self, kind: str, name: str) -> str:
        decl = self.p[kind][name]
        self.enter(name, decl)
        scope: Scope = {}
        for param in decl["params"]:
            scope[param] = self.type(decl["params"], param)
            self.use((name, param), decl["params"], param, -1)
            if scope[param][0] == "ref":
                self.now.reads.add(f"{scope[param][1]}.*")
                self.now.fails |= {"not_found"} if kind == "operations" and not decl.get("internal") else set()
        returns = self.type(decl, "returns") if "returns" in decl else None
        if kind == "functions" and not returns:
            self.problem("a fn needs a result type: `-> <type>`")
        for i, effect in enumerate(decl.get("can", [])):
            if effect in self.p["effects"]:
                self.use((effect,), decl["can"], i)
            else:
                self.problem(f"can {effect}: unknown effect" + self.hint(effect, self.p["effects"]))
        params = "".join(f", {pyname(n)}: {t!r}" for n, t in decl["params"].items())
        body = self.block(decl["body"], scope)
        self.here, self.line = name, decl.get("line")
        if returns and not ends(decl["body"]):
            self.problem(f"some path through {name} does not return {decl['returns']}")
        if kind == "functions":
            body.insert(0, "    db.tick()")
        if not decl.get("ensures"):
            return "\n".join([f"def f_{name}(db{params}):", *body, ""])
        self.now.partial = True
        if "result" in decl["params"]:
            self.problem("a parameter cannot be called `result` here: `ensures` uses it for what is returned")
        lines = [f"def f_{name}(db{params}):", *(f"    {line}" for line in ["def body():", *body]), "    v_result = body()"]
        # A `var` parameter does not exist, so the closure reads parameters only.
        inner = {**scope, "result": returns} if returns else scope
        self.in_body = False
        for i, text in enumerate(decl["ensures"]):
            try:
                code = self.typed(decl["ensures"], i, BOOL, inner)[1]
                lines += [f"    if not {code}:", f"        raise Violation({f'ensures of {name}'!r}, {text!r})"]
            except _Bad:
                self.skipped()
        return "\n".join([*lines, "    return v_result", ""])

    def close_facts(self) -> None:
        """Add to each declaration what the things it calls can do."""
        changed = True
        while changed:
            changed = False
            for facts in self.facts.values():
                for callee in [self.facts[c] for c in facts.calls if c in self.facts]:
                    for name in ("reads", "writes", "effects", "fails", "calls", "holes"):
                        mine, theirs = getattr(facts, name), getattr(callee, name)
                        changed |= not theirs <= mine
                        mine |= theirs
                    changed |= callee.partial and not facts.partial
                    facts.partial |= callee.partial


def walk_type(type_: Type) -> list[Type]:
    return [type_, *(t for part in type_[1:] if isinstance(part, tuple) for t in walk_type(part))]


# -- what a change can affect -------------------------------------------------


@dataclass
class Slice:
    """The part of a program that has to be checked again after a change."""

    invariants: set[str]
    operations: set[str]
    functions: set[str]


def slice_for(program: Program, facts: dict[str, Facts], changed: set[str]) -> Slice:
    """What must be checked again after `changed` declarations were edited.

    Covers invariants, flows, `ensures` and division by zero. A changed type,
    table or effect can alter anything, so it selects the whole program."""
    operations, functions = set(program["operations"]), set(program["functions"])
    invariants = set(program["invariants"])
    everything = Slice(invariants, operations, functions)
    if changed - operations - functions - invariants - set(program["laws"]):
        return everything
    changed = changed | {n for n, f in facts.items() if f.calls & changed}
    edited = changed & operations
    # Influence runs through state: a changed write reaches whoever reads it.
    dirty = set().union(*(facts[o].writes for o in edited))
    while more := {w for o in operations if facts[o].reads & dirty for w in facts[o].writes} - dirty:
        dirty |= more
    todo = {i for i in invariants if i in changed or facts[i].reads & dirty}
    flows = {f"{t}.{f}" for t, d in program["tables"].items() for f in d.get("flows", {})}
    chosen = edited | {o for o in operations if facts[o].partial and facts[o].reads & dirty}
    needed = (flows & dirty).union(*(facts[n].reads for n in todo | chosen))
    while found := {o for o in operations - chosen if facts[o].writes & needed}:
        chosen |= found
        needed = needed.union(*(facts[o].reads for o in found))
    return Slice(todo, chosen, changed & functions)

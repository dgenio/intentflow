"""A program is a flat table of cells. Each cell is one line with an address.

    capture.50 if paid == ok: payment.status = captured

A cell carries everything that decides whether and how it runs: its place (the
number), the loop it belongs to (`each x:`) and its guard (`if ...:`). There are
no blocks, so the order of lines in the file means nothing and any cell can be
replaced or deleted alone.

Flat code has two dangers that blocks do not, and the checker looks for both. A
name may be used where its own cell was skipped: it is then `none`, and its type
says so. And a guard may be repeated after the thing it tests has changed, so
that both halves of an "if ... else" run, or neither.

Expressions and their types come from `ifl`; cells compile straight to Python.
"""

from __future__ import annotations

import re
from collections import namedtuple
from decimal import Decimal
from pathlib import Path
from typing import Any

from ifl.check import ANY, BOOL, INT, NONE, Compiler, Facts, _Bad, pyname, walk_type
from ifl.syntax import RESERVED, Expr, Parser, SyntaxProblem, show
from ifl.values import fits, show_type
from ifl.world import App

Cell = dict[str, Any]
Table = dict[str, Cell]  #: address -> cell

FILE = "program.cells"
KINDS = {"enum": "enums", "record": "records", "effect": "effects", "fn": "functions", "op": "operations", "invariant": "invariants"}
WORDS = RESERVED | {"op", "need", "do", "each", "pass", "flow", "break", "continue"}
FORMS = (
    "enum X: a, b | record X(f: T) | Table.field: T = default | flow Table.field: a -> b | effect f(p: T) -> ok | "
    "fn f(p: T) -> T | op f(p: T) -> T | invariant x: condition | name.10 action"
)
ACTIONS = "name = E, row.field = E, need C else code, return E, fail code, insert T(...), do f(...), pass, break, continue"


class CellError(Exception):
    """The program is not valid. One line per problem, each starting with where."""


# -- one line to one cell -------------------------------------------------------


class Line(Parser):
    def atom(self) -> Expr:
        kind, text, _, pos = self.tok
        if kind == "name" and text == "unknown":  # an outcome like any other here
            self.i += 1
            return ("name", text, pos)
        return super().atom()

    def pair(self) -> tuple[str, Expr, int]:
        """`name: value`, or `name` alone when the value has the same name."""
        pos, key = self.tok[3], self.name("an argument name")
        if self.accept(":"):
            return key, self.expr(), pos
        if not self.peek(",", ")", "}"):
            raise self.error("arguments are named: write `name: value`, or `name` alone if the value is called the same")
        return key, ("name", key, pos), pos

    def args(self) -> dict[str, str]:
        self.expect("(")
        return {k: show(v) for k, v, _ in self.items(")", self.pair)}

    def items(self, close: str, item: Any) -> list[Any]:
        out = super().items(close, item)
        names = [x[0] for x in out] if item in (self.pair, self.typed) else []
        if len(set(names)) != len(names):
            raise self.error("the same name is given twice")
        return out

    def distinct(self, separator: str, what: str) -> dict[str, dict[str, str]]:
        names = self.alternatives(separator, what)
        if len(set(names)) != len(names):
            raise self.error(f"{what} is listed twice")
        return {name: {} for name in names}

    def result(self) -> str | dict[str, Any]:
        if self.accept("insert"):
            return {"table": self.name("a table"), "values": self.args()}
        if self.accept("do"):
            return {"op": self.name("an op or effect"), "args": self.args()}
        return self.value()

    def step(self) -> Cell:
        cell: Cell = {}
        if self.accept("each"):
            cell["each"] = self.name("a loop variable")
            self.expect(":")
        if self.accept("if"):
            cell["if"] = self.value()
            self.expect(":")
        if self.accept("for"):
            cell["for"] = self.name()
            if self.accept("while"):
                cell["while"] = self.value()
            else:
                self.expect("in")
                cell["in"] = show(self.disjunction())
                cell |= {"where": self.value()} if self.accept("where") else {}
            if not self.accept(":"):
                return {**cell, "act": "loop"}
        return {**cell, **self.action()}

    def action(self) -> Cell:
        if self.peek("pass", "break", "continue"):
            self.i += 1
            return {"act": self.tokens[self.i - 1][1]}
        if self.accept("fail"):
            return {"act": "fail", "code": self.name("an error code")}
        if self.accept("need"):
            cond = self.value()
            self.expect("else")
            return {"act": "require", "cond": cond, "else": self.name("an error code")}
        if self.accept("return"):
            return {"act": "return"} if self.tok[0] in ("nl", "comment") else {"act": "return", "value": self.result()}
        if self.peek("insert", "do"):
            return {"act": "run", "value": self.result()}
        var = self.accept("var")
        if self.tok[0] == "name" and self.tok[1] in WORDS and self.tokens[self.i + 1][1] == "=":
            raise self.error(f"{self.tok[1]!r} is a reserved word and cannot be a name")
        if self.tok[0] == "name" and self.tok[1] in WORDS:
            extra = ". For the other case of `if G:`, write a cell with `if not G:`" if self.peek("else") else f". Actions: {ACTIONS}"
            raise self.error(f"no action starts with {self.tok[1]!r}{extra}")
        if var or (self.tok[0] == "name" and self.tokens[self.i + 1][1] in ("=", ":")):
            cell: Cell = {"act": "var" if var else "let", "name": self.name()}
            cell |= {"type": self.type()} if self.accept(":") else {}
            self.expect("=")
            cell["value"] = self.result()
            return cell | ({"else": self.name("an error code")} if self.accept("else") else {})
        target = self.expr()
        if target[0] != "field" or not self.accept("="):
            raise self.error(f"`{show(target)}` is not an action. Actions: {ACTIONS}")
        return {"act": "set", "row": show(target[1]), "field": target[2], "value": self.value()}

    def member(self, kind: str) -> Cell:
        table = self.name("a table")
        self.expect(".")
        cell = {"kind": kind, "table": table, "field": self.name("a field")}
        self.expect(":")
        return cell

    def declaration(self) -> Cell:
        word = self.tok[1]
        if self.tokens[self.i + 1][1] == ".":
            cell = self.member("field") | {"type": self.type()}
            return cell | ({"default": self.value()} if self.accept("=") else {})
        self.i += 1
        if word == "flow":
            cell = self.member("flow") | {"pairs": []}
            while not cell["pairs"] or self.accept(","):
                old = self.name("a state")
                self.expect("->")
                cell["pairs"] += [[old, new] for new in self.alternatives("|", "a state")]
            return cell
        if word not in KINDS:
            raise self.error(f"not a cell. Cells: {FORMS}")
        cell = {"kind": word, "name": self.name()}
        if word in ("enum", "invariant"):
            self.expect(":")
            return cell | ({"expr": self.value()} if word == "invariant" else {"variants": self.distinct(",", "a variant")})
        cell["fields" if word == "record" else "params"] = self.params()
        if word == "effect":
            self.expect("->")
            return {**cell, "outcomes": list(self.distinct("|", "an outcome"))}
        if word != "record" and self.accept("->"):
            cell["returns"] = self.type()
        return cell | ({"act": "return", "value": self.value()} if word == "fn" and self.accept("=") else {})


def parse_cell(text: str) -> Cell:
    text = text.strip()
    head = re.match(r"([A-Za-z_]\w*)\.([0-9][0-9.]*)\s*", text)
    try:
        if head and not re.fullmatch(r"(0|[1-9]\d*)(\.\d*[1-9])?", head[2]):
            raise CellError("a cell number is like 10 or 12.5")
        line = Line(text[head.end() :] if head else text)
        if line.tok[0] == "comment":
            raise CellError("a comment belongs to a cell: put it at the end of the cell's line")
        cell = {"kind": "step", "owner": head[1], "n": head[2], **line.step()} if head else line.declaration()
        if line.tok[0] == "comment":
            cell["note"] = line.tok[1][1:].strip()
            line.i += 1
        if line.tok[0] != "nl":
            raise line.error(f"unexpected {line.found()}")
    except (SyntaxProblem, CellError) as exc:
        raise CellError(f"`{text}`: {getattr(exc, 'message', exc)}") from None
    return cell


# -- and back -------------------------------------------------------------------


def address(cell: Cell) -> str:
    if cell["kind"] == "step":
        return f"{cell['owner']}.{cell['n']}"
    if "table" in cell:
        return f"{'flow ' if cell['kind'] == 'flow' else ''}{cell['table']}.{cell['field']}"
    return cell["name"]


def group(cell: Cell) -> str:
    """The declaration that a cell belongs to."""
    return cell.get("owner") or cell.get("table") or cell["name"]


def print_cell(cell: Cell) -> str:
    def part(before: str, key: str, after: str = "") -> str:
        return f"{before}{cell[key]}{after}" if key in cell else ""

    def pairs(given: dict[str, str], short: bool = True) -> str:
        return ", ".join(k if short and k == v else f"{k}: {v}" for k, v in given.items())

    kind, at, act, value = cell["kind"], address(cell), cell.get("act"), cell.get("value")
    if isinstance(value, dict):
        value = f"insert {value['table']}({pairs(value['values'])})" if "table" in value else f"do {value['op']}({pairs(value['args'])})"
    if kind == "step":
        text = at + part(" each ", "each", ":") + part(" if ", "if", ":") + part(" for ", "for")
        text += part(" while ", "while") + part(" in ", "in") + part(" where ", "where") + ":" * ("for" in cell and act != "loop")
        text += {
            "let": lambda: f" {cell['name']}{part(': ', 'type')} = {value}{part(' else ', 'else')}",
            "var": lambda: f" var {cell['name']}{part(': ', 'type')} = {value}",
            "set": lambda: f" {cell['row']}.{cell['field']} = {value}",
            "require": lambda: f" need {cell['cond']} else {cell['else']}",
            "fail": lambda: f" fail {cell['code']}",
            "return": lambda: f" return {value}" if value else " return",
            "run": lambda: f" {value}",
            "loop": lambda: "",
        }.get(act, lambda: f" {act}")()
    elif kind == "flow":
        olds = dict.fromkeys(old for old, _ in cell["pairs"])
        text = f"{at}: " + ", ".join(f"{old} -> {' | '.join(b for a, b in cell['pairs'] if a == old)}" for old in olds)
    elif kind == "field":
        text = f"{at}: {cell['type']}{part(' = ', 'default')}"
    elif kind in ("enum", "invariant"):
        text = f"{kind} {at}: {cell['expr'] if kind == 'invariant' else ', '.join(cell['variants'])}"
    else:
        text = f"{kind} {at}({pairs(cell['fields' if kind == 'record' else 'params'], False)}){part(' -> ', 'returns')}"
        text += f" -> {' | '.join(cell['outcomes'])}" if kind == "effect" else part(" = ", "value")
    return text + part("  # ", "note")


def ordered(cells: Table) -> list[Cell]:
    """Canonical order: types, tables, effects, fns, ops, invariants; steps by number."""
    rank = {k: i for i, k in enumerate(["enum", "record", "field", "effect", "fn", "op", "invariant"])}
    first: dict[str, tuple[int, int]] = {}
    for i, cell in enumerate(cells.values()):
        if cell["kind"] in rank:
            first.setdefault(group(cell), (rank[cell["kind"]], i))

    def key(cell: Cell) -> tuple[Any, ...]:
        place = Decimal(cell["n"]) + 1 if cell["kind"] == "step" else int(cell["kind"] == "flow")
        return *first.get(group(cell), (9, 0)), place

    return sorted(cells.values(), key=key)


def print_cells(cells: Table) -> str:
    """The file. Blank lines, which cost next to nothing, separate tables, fns and ops."""
    out, last = "", None
    for cell in ordered(cells):
        here = group(cell) if cell["kind"] in ("step", "op", "field", "flow") else cell["kind"]
        out += ("\n" if last not in (None, here) else "") + print_cell(cell) + "\n"
        last = here
    return out


def parse_cells(text: str) -> Table:
    cells: Table = {}
    problems = []
    for number, line in enumerate(text.splitlines(), 1):
        try:
            if line.strip():
                cell = parse_cell(line)
                if address(cell) in cells:
                    raise CellError(f"{address(cell)} is defined twice")
                cells[address(cell)] = cell
        except CellError as exc:
            problems.append(f"line {number}: {exc}")
    if problems:
        raise CellError("\n".join(problems))
    return cells


# -- checking and compiling -----------------------------------------------------

#: One loop depth: its variable, the names known, indentation, guards that hold.
Frame = namedtuple("Frame", "var scope depth held")


def assemble(cells: Table) -> dict[str, dict[str, Any]]:
    """The declarations in the form that `ifl`'s checker reads. It shares the
    cells' own dicts, so that a renaming can be made in place."""
    p: dict[str, dict[str, Any]] = {k: {} for k in [*KINDS.values(), "tables"]}
    for cell in ordered(cells):
        kind = cell["kind"]
        if kind in ("field", "flow"):
            table = p["tables"].setdefault(cell["table"], {"fields": {}, "flows": {}})
            table[f"{kind}s"][cell["field"]] = cell if kind == "field" else cell["pairs"]
        elif kind != "step":
            p[KINDS[kind]][cell["name"]] = cell
        if kind in ("fn", "op"):
            # `body` only tells the base class that every path ends; `block` checks that.
            cell |= {"body": [{"do": "fail"}], "can": []}
        if kind == "effect":
            p["enums"][f"{cell['name']} outcome"] = {"variants": {o: {} for o in [*cell["outcomes"], "unknown"]}}
    return p


def conjuncts(node: Expr) -> list[Expr]:
    if node[:2] == ("bin", "and"):
        return conjuncts(node[2]) + conjuncts(node[3])
    if node[0] == "bin" and node[1] in ("==", "!=") and node[2][0] == "name" and node[3] == ("none",):
        return [node[2] if node[1] == "!=" else ("not", node[2])]
    return [node]


def names_in(node: Any) -> set[str]:
    if not isinstance(node, tuple):
        return set()
    return set().union({node[1]} if len(node) == 3 and node[0] == "name" else (), *map(names_in, node))


def outcomes_in(node: Any, name: str) -> set[str]:
    """The outcomes that a guard asks `name` about, as `name == x` or `name in [x, y]`."""
    if not isinstance(node, tuple) or node[:1] == ("not",):
        return set()
    if node[:2] == ("bin", "==") and node[2][:2] == ("name", name):
        return {node[3][1]}
    if node[:1] == ("in",) and node[1][:2] == ("name", name) and node[2][0] == "list":
        return {n[1] for n in node[2][1]}
    return set().union(*(outcomes_in(part, name) for part in node))


class Cells(Compiler):
    def __init__(self, cells: Table) -> None:
        self.cells = cells
        #: name -> (guards that held for its cell, its type when they do)
        self.given: dict[str, tuple[frozenset[str], Any]] = {}
        #: address -> what its guard, and what its action, reads and changes
        self.asks: dict[str, Facts] = {}
        self.does: dict[str, Facts] = {}
        super().__init__(assemble(cells))

    def run(self) -> str:
        self.steps: dict[str, list[Cell]] = {n: [] for kind in ("functions", "operations") for n in self.p[kind]}
        for cell in ordered(self.cells):
            self.here = address(cell)
            if cell["kind"] == "flow" and self.here[5:] not in self.cells:
                self.problem("there is no such field")
            if cell["kind"] == "step" and cell["owner"] not in self.steps:
                self.problem(f"there is no op or fn {cell['owner']!r}" + self.hint(cell["owner"], self.steps))
            elif cell["kind"] == "step" or "act" in cell:
                self.steps[group(cell)].append(cell)
        return super().run()

    def close_facts(self) -> None:
        super().close_facts()
        for name, decl in self.p["operations"].items():
            decl["can"] = sorted(self.facts[name].effects)  # derived here, so never written
        for facts in [*self.asks.values(), *self.does.values()]:
            for callee in [self.facts[c] for c in facts.calls if c in self.facts]:
                facts.reads |= callee.reads
                facts.writes |= callee.writes
                facts.effects |= callee.effects
        for steps in self.steps.values():
            self.stale_guards([c for c in steps if c["kind"] == "step"])

    def stale_guards(self, steps: list[Cell]) -> None:
        """In blocks a condition is tested once. Here it is tested by every cell that
        repeats it, so nothing between two such cells may change what they ask about."""
        for j, later in enumerate(steps):
            for i, earlier in enumerate(steps[:j]):
                a, b = address(earlier), address(later)
                shared = self.asks[a].reads & self.asks[b].reads if a in self.asks and b in self.asks else set()
                # Other ops can run during an effect, and may change any table.
                outside = any("." in place or place in self.p["effects"] for place in shared)
                between = [(address(c), self.does[address(c)]) for c in steps[i:j] if address(c) in self.does]
                at = next((x for x, does in between if shared & does.writes or (outside and does.effects)), None)
                if shared and at and earlier["act"] not in ("return", "fail"):
                    self.here, what = b, ", ".join(sorted(shared))
                    self.problem(
                        f"its guard reads {what}, as the guard of {a} does, but {at} may change that in between. Give the test its "
                        f"own cell, before {a} to use the old value or after {at} to use the new one: `chosen = {later['if']}`, "
                        "and guard with `if chosen:`"
                    )
                    break

    @staticmethod
    def unwrap(got: Any, want: Any = None) -> str:
        if got[0] != "opt" or not (want is None or fits(got[1], want)):
            return ""
        return (
            "; it is none if nothing was found or its own cell was skipped. Guard this cell with `if name:` or with the same guard "
            "as that cell (one that reads no table or var), or use `?? default`, or end that cell with `else error_code`"
        )

    def typed(self, holder: Any, key: Any, want: Any, scope: Any) -> tuple[Any, str]:
        self.at = (holder, key)
        got, code = self.expr(Line(holder[key]).expr(), scope, want)
        if want and not fits(got, want):
            raise self.bad(f"`{holder[key]}` is {show_type(got)}, but {show_type(want)} is needed" + self.unwrap(got, want))
        return got, code

    def variant(self, name: str, want: Any) -> str | None:
        """A name compared with something already found wrong is no second problem."""
        homes = [e for e, decl in self.p["enums"].items() if name in decl["variants"]]
        return homes[0] if want == ANY and homes else super().variant(name, want)

    def x_call(self, node: Expr, scope: Any, want: Any) -> Any:
        if node[1] in self.p["effects"] or node[1] in self.p["operations"]:
            raise self.bad(f"{node[1]} changes things: give it its own cell, `name = do {node[1]}(argument: value)`")
        return super().x_call(node, scope, want)

    # -- the cells of one fn or op
    def block(self, body: Any, scope: Any) -> list[str]:
        steps, returns, out, total = self.steps[self.owner], self.cells[self.owner].get("returns"), [], self.now
        if not steps:
            self.problem(f"has no cells: add `{self.owner}.10 ...`")
        self.frames = [Frame("", dict(scope), 1, frozenset())]
        for i, cell in enumerate(steps):
            self.here, self.next, depth = address(cell), steps[i + 1 :], len(self.frames)
            self.now = self.does[self.here] = Facts()
            try:
                out += self.step(cell)
            except _Bad:  # go on, so that one edit gets all its problems at once
                if "for" in cell and len(self.frames) <= depth:
                    top = self.frames[-1]
                    self.frames.append(Frame(cell["for"], {**top.scope, cell["for"]: ANY}, top.depth + 1, top.held))
                if cell.get("act") in ("let", "var"):
                    self.frames[-1].scope.setdefault(cell["name"], ANY)
            for facts in filter(None, (self.now, self.asks.get(self.here))):
                for name in ("reads", "writes", "effects", "calls"):
                    getattr(total, name).update(getattr(facts, name) - self.vars)
            leaves = cell["act"] in ("return", "fail", "break", "continue") and not cell.keys() & {"if", "for"}
            if leaves and self.next and self.next[0].get("each") == cell.get("each"):
                self.here = address(self.next[0])
                self.problem(f"can never run: {address(cell)} comes first and always leaves")
        self.now, self.here = total, self.owner
        if returns and steps and (not leaves or "each" in cell):
            self.problem(f"must end with a cell that always runs, without a guard or loop: `{self.owner}.N return <{returns}>`")
        return out

    def step(self, cell: Cell) -> list[str]:
        loop = cell.get("each", "")
        if loop not in [f.var for f in self.frames]:
            raise self.bad(f"no loop over {loop!r} is running here: its cells must directly follow `for {loop} in ...`")
        while self.frames[-1].var != loop:
            self.frames.pop()
        if loop:
            self.use((self.owner, loop), cell, "each")
        frame, out = self.frames[-1], []
        scope, held, depth = dict(frame.scope), frame.held, frame.depth
        if "if" in cell:
            test, held = self.guard(cell, scope, held)
            out.append("    " * depth + f"if {test}:")
            depth += 1
        if "for" in cell:
            out += ["    " * depth + text for text in self.loop(cell, scope)]
            depth += 1
            scope |= {v: frame.scope[v] for v in self.vars & set(frame.scope)}  # a var may change in the loop
            frame = Frame(cell["for"], scope, depth, held)
            self.frames.append(frame)
            if cell["act"] == "loop" and (not self.next or self.next[0].get("each") != cell["for"]):
                raise self.bad(f"nothing runs in this loop: follow it with `each {cell['for']}: ...` cells")
        known, guarded = set(frame.scope), "if" in cell and "for" not in cell
        out += ["    " * depth + text for text in self.act(cell, scope, frame.scope, held if guarded else None)]
        if guarded and set(frame.scope) - known:
            out.append("    " * (depth - 1) + f"else: {pyname(cell['name'])} = None")
        return out

    def guard(self, cell: Cell, scope: Any, held: frozenset[str]) -> tuple[str, frozenset[str]]:
        """The test as Python, and what then holds. Narrows the types in `scope`."""
        does, asks, tests, now = self.now, Facts(), [], set(held)
        self.at = (cell, "if")
        for part in conjuncts(Line(cell["if"]).expr()):
            self.now = Facts(reads=names_in(part) & self.vars)
            tests.append(self.test(part, scope))
            proof = set(now)
            self.assume(part, scope, proof)
            # What reads tables may be different next time, so it proves nothing to other cells.
            now = now | {f"{self.here} ran"} if self.now.reads or self.now.calls else proof
            asks.reads |= self.now.reads
            asks.calls |= self.now.calls
        self.now, self.asks[self.here] = does, asks
        return " and ".join(tests), frozenset(now)

    def test(self, node: Expr, scope: Any) -> str:
        """A condition in which a name that may be none asks whether it has a value."""
        if node[0] == "bin" and node[1] in ("and", "or"):
            return f"({self.test(node[2], scope)} {node[1]} {self.test(node[3], scope)})"
        if node[0] == "not":
            return f"(not {self.test(node[1], scope)})"
        if node[0] == "name" and scope.get(node[1], ANY)[0] == "opt":
            if scope[node[1]][1] == BOOL:
                raise self.bad(f"{node[1]} may be none, true or false here: write `{node[1]} == true` or `== false`")
            return f"({self.expr(node, scope)[1]} is not None)"
        left = node[2][1] if node[0] == "bin" and node[2][0] == "name" else None
        if left and left not in scope and not any(left in e["variants"] for e in self.p["enums"].values()):
            raise self.bad(f"unknown name {left!r}" + self.hint(left, scope))
        return self.boolean(node, scope)

    def assume(self, part: Expr, scope: Any, held: set[str]) -> None:
        """Add what follows from `part` to `held`, and narrow the types in `scope`."""

        def fixed(n: Expr) -> bool:
            return n[0] in ("int", "text", "bool") or (n[0] == "name" and n[1] not in scope)

        name = part[1] if part[0] == "name" else None
        if part[:2] == ("bin", "==") and part[2][0] == "name" and fixed(part[3]):
            name = part[2][1]
        if part[0] == "in" and part[1][0] == "name" and part[2][0] == "list" and all(map(fixed, part[2][1])):
            name = part[1][1]
        present = name in scope and scope[name][0] == "opt"
        held |= {f"{name} != none"} if present else set()
        held |= {show(part)} if part[0] != "name" or not present else set()
        held |= self.given[name][0] if name in self.given else set()
        for other, now in scope.items():
            needs, type_ = self.given.get(other, (frozenset(), now))
            if needs <= held:
                scope[other] = type_[1] if type_[0] == "opt" and f"{other} != none" in held else type_

    def loop(self, cell: Cell, scope: Any) -> list[str]:
        var = pyname(cell["for"])
        if "while" in cell:
            cond = self.typed(cell, "while", BOOL, scope)[1]
            self.name(cell, "for", scope, INT)
            return [f"{var} = -1", f"while {cond}:", f"    db.tick(); {var} += 1"]
        type_, source = self.typed(cell, "in", None, scope)
        if type_[0] != "list":
            hint = "; use keys(m) or values(m)" if type_[0] == "map" else self.unwrap(type_)
            raise self.bad(f"cannot go through {show_type(type_)}{hint}")
        self.name(cell, "for", scope, type_[1])
        if "where" in cell:
            source = f"tuple({var} for {var} in {source} if {self.typed(cell, 'where', BOOL, scope)[1]})"
        return [f"for {var} in {source}:"]

    def name(self, cell: Cell, key: str, scope: Any, type_: Any) -> None:
        name = cell[key]
        if name in WORDS or any(name in names for names in self.p.values()):
            raise self.bad(f"{name!r} already means something else; choose another name")
        if name in scope:
            raise self.bad(f"{name} already has a value, and a name has only one. Use another name, or `var` for one that changes")
        self.use((self.owner, name), cell, key)
        self.given.pop(name, None)
        scope[name] = type_

    def act(self, cell: Cell, scope: Any, outer: Any, held: frozenset[str] | None) -> list[str]:
        """Python for the action. `scope` is for reading; new names go to `outer`."""
        act = cell["act"]
        if act in ("pass", "loop", "break", "continue"):
            if act in ("break", "continue") and len(self.frames) == 1:
                raise self.bad(f"`{act}` only works in a loop, as `each x: if done: {act}`")
            return ["pass" if act == "loop" else act]
        if act in ("fail", "require", "set"):
            return getattr(self, f"s_{act}")(cell, scope)
        if act == "run":
            return [self.result(cell, scope)[1]]
        if act == "return":
            returns = self.cells[self.owner].get("returns")
            if bool(returns) != ("value" in cell):
                missing = f"declare what {self.owner} returns: `-> <type>` after its parameters"
                raise self.bad(f"{self.owner} must return {returns}" if returns else missing)
            return [f"return {self.result(cell, scope, self.known(returns))[1]}" if returns else "return None"]
        name, code_ = cell["name"], cell.get("else")
        again = act == "let" and name in self.vars and name in outer
        want = outer[name] if again else self.type(cell, "type") if "type" in cell else None
        type_, code = self.result(cell, scope, ("opt", want) if want and code_ else want)
        lines = [f"{pyname(name)} = {code}"]
        if code_:
            if type_[0] != "opt":
                raise self.bad(f"`else {code_}` needs a value that may be none, not {show_type(type_)}")
            type_ = type_[1]
            lines += [f"if {pyname(name)} is None: raise Fail({code_!r})"]
        if again:
            self.use((self.owner, name), cell, "name")
            self.now.writes.add(name)
            return lines
        type_ = want or type_
        if ANY in walk_type(type_) or NONE in walk_type(type_):
            raise self.bad(f"say what type this is: `{name}: <type> = ...`")
        if act == "var" and held is not None:
            raise self.bad("a var must start in a cell without a guard")
        self.name(cell, "name", outer, type_)
        if act == "var":
            self.vars.add(name)
        elif held is not None:
            self.given[name] = (held, type_)
            outer[name] = type_ if type_[0] == "opt" else ("opt", type_)
        return lines

    def result(self, cell: Cell, scope: Any, want: Any = None) -> tuple[Any, str]:
        """An expression, `insert T(...)` or `do f(...)`: its type and its Python."""
        value = cell["value"]
        if isinstance(value, str):
            return self.typed(cell, "value", want, scope)
        if "table" in value:
            type_, code = ("ref", value["table"]), self.s_insert(value, scope)[0]
        elif value["op"] in self.p["effects"]:
            type_, code = ("named", f"{value['op']} outcome"), self.perform(cell, scope)
        elif value["op"] in self.p["operations"]:
            self.changes("run an op")
            self.now.calls.add(value["op"])
            decl = self.p["operations"][value["op"]]
            type_ = self.known(decl["returns"]) if "returns" in decl else NONE
            code = f"f_{value['op']}({', '.join(['db', *self.arguments(value, decl['params'], scope).values()])})"
            if type_ == NONE and cell["act"] != "run":
                raise self.bad(f"{value['op']} does not return a value")
        elif value["op"] in self.p["functions"]:
            raise self.bad(f"{value['op']} is a fn, so leave out `do` and do not name its arguments")
        else:
            raise self.bad(f"no op or effect {value['op']!r}" + self.hint(value["op"], [*self.p["operations"], *self.p["effects"]]))
        if want and not fits(type_, want):
            raise self.bad(f"this is {show_type(type_)}, but {show_type(want)} is needed" + self.unwrap(type_, want))
        return type_, code

    def arguments(self, value: dict[str, Any], params: dict[str, str], scope: Any) -> dict[str, str]:
        name, args = value["op"], value["args"]
        self.use((name,), value, "op")
        for key in args:
            self.member(name, key, params, "parameter")
            self.use((name, key), args, key, -1)
        if missing := [k for k in params if k not in args]:
            raise self.bad(f"{name} needs {', '.join(missing)}")
        return {k: self.typed(args, k, self.known(t), scope)[1] for k, t in params.items()}

    def perform(self, cell: Cell, scope: Any) -> str:
        self.changes("perform effects")
        name, decl, found = cell["value"]["op"], self.p["effects"][cell["value"]["op"]], set()
        if cell["act"] != "let" or "else" in cell:
            raise self.bad(f"keep the outcome, `paid = do {name}(...)`, and add a cell for each one, `if paid == ok: ...`")
        self.now.effects.add(name)
        self.now.writes.add(name)
        for later in self.next:
            if later.get("name") == cell["name"]:
                break
            found |= outcomes_in(Line(later["if"]).expr(), cell["name"]) if "if" in later else set()
        for outcome in [*decl["outcomes"], "unknown"]:
            if outcome not in found:
                why = " (the reply was lost: it may or may not have happened)" if outcome == "unknown" else ""
                self.problem(f"{name} can answer {outcome}{why}: add a cell `if {cell['name']} == {outcome}: ...`, or `...: pass`")
        args = ", ".join(f"{k!r}: {code}" for k, code in self.arguments(cell["value"], decl["params"], scope).items())
        return f"db.perform({name!r}, **{{{args}}})"

    def unused(self) -> list[str]:
        used = {(u.entity, u.where) for u in self.uses}
        lets = {at: (c["owner"], c["name"]) for at, c in self.cells.items() if c.get("act") == "let" and isinstance(c["value"], str)}
        return [f"{at}: nothing uses {e[1]}" for at, e in lets.items() if not any(u == e and w != at for u, w in used)]


def compile_cells(cells: Table) -> Cells:
    compiled = Cells(cells)
    if compiled.problems:
        raise CellError("\n".join(dict.fromkeys(map(str, compiled.problems))))
    return compiled


def build(compiled: Cells) -> App:
    names: dict[str, Any] = {}
    # dont_inherit: this file's __future__ import would turn annotations into text.
    exec(compile(compiled.source, "<cells>", "exec", dont_inherit=True), names)  # noqa: S102 - our own output

    def entry(params: dict[str, str], f: Any) -> tuple[dict[str, str], Any]:
        return params, lambda world, **args: f(world, *(args[k] for k in params))

    def routines(kind: str) -> dict[str, Any]:
        return {n: entry(compiled.p[kind][n]["params"], f) for n, f in names[kind.upper()].items()}

    return App(
        tables=names["TABLES"],
        effects=names["EFFECTS"],
        operations=routines("operations"),
        functions=routines("functions"),
        invariants=names["INVARIANTS"],
        schema=names["SCHEMA"],
        flows={key: frozenset(pairs) for key, pairs in names["FLOWS"].items()},
    )


def read(directory: str | Path) -> Table:
    return parse_cells((Path(directory) / FILE).read_text())


def load(directory: str | Path) -> App:
    return build(compile_cells(read(directory)))

"""A program is an unordered set of named rules; operations are what they add up to.

A rule names the event it listens to: an operation being asked, an effect ending,
a row being added, or a field getting a value. What a rule does is a set of changes
to one state, not a sequence of steps, so rules on one event need no order:

  1. Rules that `refuse` or `stop` are tried first. If two could end a request
     differently, the program must say which goes first, or it does not load.
  2. The other rules on the event all read the state as it was and change it
     together. Their changes are events too, so more rules may follow. Within one
     such moment a field gets one value; two different ones are a `contradiction`.
  3. When nothing more follows, rules that `refuse` a new row or value look at the
     result and can still undo it all. Then everything is saved, and only then are
     effects performed, each followed by the moment of its outcome.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from itertools import combinations
from pathlib import Path
from typing import Any

from ifl.check import ANY, BOOL, INT, NONE, Compiler, _Bad, pyname, walk_type
from ifl.syntax import KINDS, RESERVED, Parser, SyntaxProblem, parse_expr, show
from ifl.values import BUILTINS, parse_type, show_type
from ifl.world import App, Fail, Violation, World, copy_state

FILE = "program.rules"
WORDS = {
    "enum": "enums", "record": "records", "table": "tables", "effect": "effects", "fact": "functions",
    "operation": "operations", "invariant": "invariants", "rule": "rules",
}  # fmt: skip
ENDS = ("refuse", "stop")
ACTIONS = (*ENDS, "set", "add", "perform", "return", "fail", "nothing")
CLAUSES = ("on", "if", "for", "given", *ACTIONS, "instead", "after", "before")
#: a line that starts with one of these continues the line before it
CONTINUES = {*"+-*/%|<>", "??", "->", "==", "!=", "<=", ">=", "and", "or", "in", "implies", "then", "else", "where"}


class ProgramProblem(Exception):
    """The program is not valid. The text has one line for each problem."""


# -- reading ------------------------------------------------------------------


@dataclass
class Declaration:
    kind: str
    name: str
    body: dict[str, Any]
    start: int  #: where its text starts in the source, with the comment above it
    end: int


class RuleParser(Parser):
    def __init__(self, source: str) -> None:
        super().__init__(source)
        self.source, tokens, breaks = source, [], []
        for token in self.tokens:
            if token[0] in ("nl", "comment"):
                breaks.append(token)
            else:
                tokens += [token] if token[0] in ("op", "name") and token[1] in CONTINUES else [*breaks, token]
                breaks = []
        self.tokens = tokens

    def unique(self, items: list[tuple]) -> dict[str, Any]:
        if twice := [name for name, n in Counter(item[0] for item in items).items() if n > 1]:
            raise self.error(f"{twice[0]!r} is given twice")
        return {item[0]: item[1] for item in items}

    def params(self) -> dict[str, str]:
        self.expect("(")
        return self.unique(self.items(")", self.typed))

    def values(self, close: str) -> dict[str, str]:
        return {k: show(v) for k, v in self.unique(self.items(close, self.pair)).items()}

    def declarations(self) -> list[Declaration]:
        out: list[Declaration] = []
        while True:
            self.skip()
            kind, word, line, at = self.tok
            if kind == "end":
                return out
            if word not in WORDS or self.i and self.tokens[self.i - 1][0] != "nl":
                raise self.error(f"expected {', '.join(WORDS)} on a new line; found {self.found()}")
            self.i += 1
            name = self.name()
            if any(d.name == name for d in out):
                raise SyntaxProblem(f"{name} is declared twice", line)
            body = {**self.body(word), "line": line}
            last = next(t for t in reversed(self.tokens[: self.i]) if t[0] not in ("nl", "comment"))
            end = self.source.find("\n", last[3] + len(last[1]))
            above = self.source[:at].split("\n")[:-1]
            while above and above[-1].startswith("#"):
                above.pop()
            start = sum(len(text) + 1 for text in above)
            out.append(Declaration(WORDS[word], name, body, start, len(self.source) if end < 0 else end))

    def body(self, word: str) -> dict[str, Any]:
        if word == "table":
            return self.table()
        if word == "rule":
            return self.rule()
        if word == "invariant":
            self.expect(":")
            return {"expr": self.value()}
        if word in ("enum", "record"):
            self.expect("{")
            if word == "enum":
                return {"variants": self.unique(self.items("}", lambda: (self.name("a variant"), {})))}
            return {"fields": self.unique(self.items("}", self.typed))}
        out: dict[str, Any] = {"params": self.params()}
        if word == "effect":
            self.expect("->")
            return {**out, "outcomes": self.alternatives("|", "an outcome")}
        if self.accept("->"):
            out["returns"] = self.type()
        elif word == "fact":
            raise self.error("a fact needs a type: `fact name(...) -> <type> = <expression>`")
        if word == "fact":
            self.expect("=")
            out["given"] = []
            self.skip()
            while self.accept("given"):
                out["given"].append(self.given())
                self.skip()
            out["expr"] = self.value()
        return out

    def given(self) -> dict[str, str]:
        name = self.name()
        self.expect("=")
        return {"name": name, "given": self.value(), **({"else": self.value()} if self.accept("else") else {})}

    def rule(self) -> dict[str, Any]:
        rule: dict[str, Any] = {k: [] for k in ("on", "when", "do", "instead", "after", "before")}

        def several(item: Callable) -> list[Any]:
            out = [item()]
            while self.accept(","):
                self.wrap()
                out.append(item())
            return out

        while True:
            self.skip()
            word = self.tok[1]
            if self.tok[0] == "end" or word in WORDS:
                return rule
            if not self.peek(*CLAUSES):
                before = self.tokens[self.i - 1][1].strip()
                raise self.error(
                    f"expected {', '.join(CLAUSES)} or a new declaration; found '{f'{before} {self.tok[1]}'.strip()}'"
                )
            self.i += 1
            if word == "on":
                rule["on"] += several(self.event)
            elif word in ("instead", "after", "before"):
                if word == "instead":
                    self.expect("of")
                rule[word] += several(lambda: self.name("a rule"))
            elif word in ACTIONS:
                rule["do"].append({"do": word, **self.action(word)})
            elif rule["do"]:
                raise self.error(f"`{word}` belongs before what the rule does")
            elif word == "if":
                rule["when"].append({"if": self.value()})
            elif word == "given":
                rule["when"].append(self.given())
            else:
                name, source, cond = self.tail()
                rule["when"] += [{"for": show(source), "name": name}, *([{"if": show(cond)}] if cond else [])]

    def event(self) -> dict[str, str]:
        name = self.name("an operation, effect or table")
        if name == "new" and self.tok[0] == "name":
            event = {"new": self.name("a table")}
        elif self.accept("."):
            event = {"table": name, "field": self.name("a field"), **({"value": self.value()} if self.accept("=") else {})}
        elif self.tok[0] == "name" and not self.peek(*CLAUSES):
            return {"effect": name, "outcome": self.name("an outcome")}
        else:
            return {"operation": name}
        if not self.accept("as"):
            raise self.error("give the row a name: `as <name>` after the table or value")
        return {**event, "as": self.name()}

    def action(self, word: str) -> dict[str, Any]:
        if word in ("refuse", "fail"):
            return {"code": self.name("an error code")}
        if word == "return" or word == "stop" and self.accept("with"):
            return {"value": self.value()}
        if word == "set":
            target = self.postfix()
            if target[0] != "field":
                raise self.error(f"only a row's field can be set, not `{show(target)}`")
            sign = "+" if self.accept("+") else "-" if self.accept("-") else ""
            self.expect("=")
            return {"row": show(target[1]), "field": target[2], "sign": sign, "value": self.value()}
        if word == "add":
            name = self.name("a table or name")
            out = {"name": name, "table": self.name("a table")} if self.accept("=") else {"table": name}
            self.expect("{")
            return {**out, "args": self.values("}")}
        if word == "perform":
            effect = self.name("an effect")
            self.expect("(")
            return {"effect": effect, "args": self.values(")")}
        return {}


# -- checking -----------------------------------------------------------------

#: ("operation", o), ("effect", e, outcome), ("new", table), ("field", table, field)
#: for any value of the field, or ("field", table, field, value) for one
Key = tuple


def describe(key: Key) -> str:
    if key[0] == "new":
        return f"new {key[1]}"
    if key[0] == "field":
        value = str(key[3]).lower() if key[3:] and isinstance(key[3], bool) else "".join(map(str, key[3:]))
        return f"{key[1]}.{key[2]}" + (f" = {value}" if key[3:] else "")
    return " ".join(key[1:])


@dataclass(eq=False)
class Step:
    """A rule as it applies to one of its events."""

    rule: str
    key: Key
    row: str  #: what the rule calls the row, for events about a row
    ends: bool  #: does it end the request?
    source: str = ""  #: Python for `match`, which gives a tuple of values for each time the rule applies
    match: Any = None
    actions: list[tuple] = field(default_factory=list)  #: (kind, ...), with Python lambdas as text until linked
    raises: list[tuple[Key, set | None]] = field(default_factory=list)  #: with the possible values; None: any
    sets: list[tuple[str, dict]] = field(default_factory=list)
    performs: list[str] = field(default_factory=list)
    returns: bool = False
    always: bool = True
    loops: bool = False

    def hears(self, key: Key, values: set | None = None) -> bool:
        return self.key[:3] == key and (len(self.key) < 4 or values is None or self.key[3] in values)


def mentions(node: Any) -> Iterator[str]:
    if isinstance(node, tuple):
        if node[:1] == ("name",) and isinstance(node[1], str):
            yield node[1]
        for part in node:
            yield from mentions(part)


def python(names: Any) -> str:
    return "".join(f", {pyname(n)}" for n in names)


class Weaver(Compiler):
    """Checks every declaration, and that the rules fit together."""

    def __init__(self, declarations: list[Declaration]) -> None:
        self.rules = {d.name: d.body for d in declarations if d.kind == "rules"}
        self.steps: list[Step] = []
        self.decisions: dict[str, list[Step]] = {}  #: operation -> in the order they are tried
        self.rank: dict[str, int] = {}  #: rule -> position in an order that respects after and before
        self.earlier: dict[str, set[str]] = {}  #: rule -> the rules that were said to come before it
        self.useful: set[frozenset[str]] = set()  #: pairs of rules for which an order matters
        self.notes: list[str] = []
        super().__init__({k: {d.name: d.body for d in declarations if d.kind == k} for k in KINDS})

    def about(self, name: str, message: str) -> None:
        decl = self.rules.get(name) or self.p["operations"].get(name) or self.p["effects"].get(name) or {}
        self.here, self.line = name, decl.get("line")
        self.problem(message)

    @staticmethod
    def attempt(check: Callable, *args: Any) -> Any:
        try:
            return check(*args)
        except _Bad:  # already recorded
            return None

    def run(self) -> str:
        p = self.p
        for name in [n for k in KINDS for n in p[k]] + list(self.rules):
            if name in BUILTINS or name in RESERVED:
                self.about(name, f"{name!r} is built in; choose another name")
        out = [self.schema(), self.tables(), self.effects()]
        for name, decl in [*p["functions"].items(), *p["operations"].items()]:
            self.enter(name, decl)
            for holder, key in [*((decl["params"], n) for n in decl["params"]), (decl, "returns")]:
                key in holder and self.type(holder, key)
        if self.problems:  # nothing that uses these can be checked
            return ""
        for name, decl in p["functions"].items():
            self.enter(name, decl)
            out.append(self.attempt(self.fact, name, decl) or "")
        for name, decl in p["invariants"].items():
            self.enter(name, decl)
            _, code = self.attempt(self.typed, decl, "expr", BOOL, {}) or ("", "")
            out.append(f"def i_{name}(db):\n    return {code}\n")
        for name, rule in self.rules.items():
            self.enter(name, rule)
            if not rule["on"] or not rule["do"]:
                self.problem("a rule needs `on <event>` and something to do (or `nothing`)")
            for event in rule["on"]:
                if step := self.attempt(self.step, name, rule, event):
                    keys = [s.key for s in self.steps if s.rule == name]
                    if {step.key, step.key[:3]} & {*keys, *(k[:3] for k in keys if len(step.key) < 4)}:
                        self.problem(f"listens to {describe(step.key)} twice")
                    self.steps.append(step)
        self.close_facts()
        for check in (self.check_relations, self.check_operations, self.check_moments):
            if not self.problems:
                check()
        return "\n".join(out)

    def named(self, kind: str, name: str, what: str) -> dict[str, Any]:
        if name not in self.p[kind]:
            raise self.bad(f"unknown {what} {name!r}" + self.hint(name, self.p[kind]))
        return self.p[kind][name]

    @staticmethod
    def constants(text: str, scope: dict) -> set | None:
        """The values an expression can have, if that is evident; else None."""

        def of(node: tuple) -> set | None:
            if node[0] == "if":
                yes, no = of(node[2]), of(node[3])
                return None if yes is None or no is None else yes | no
            fixed = node[0] in ("int", "text", "bool") or node[0] == "name" and node[1] not in scope
            return {node[1]} if fixed else None

        return of(parse_expr(text))

    def given(self, clause: dict[str, str], scope: dict) -> tuple[dict, str, bool]:
        """`given x = value`: the scope with x, the Python, and whether it can be none."""
        type_, code = self.typed(clause, "given", None, scope)
        if ANY in walk_type(type_) or type_ == NONE:
            raise self.bad(f"`{clause['given']}` has no clear type")
        maybe = type_[0] == "opt"
        return self.bind(scope, clause["name"], type_[1] if maybe else type_), f"{pyname(clause['name'])} = {code}", maybe

    def fact(self, name: str, decl: dict[str, Any]) -> str:
        scope = {n: self.type(decl["params"], n) for n in decl["params"]}
        lines, want = [f"def f_{name}(db{python(scope)}):", "    db.tick()"], self.type(decl, "returns")
        for clause in decl["given"]:
            other = self.typed(clause, "else", want, scope)[1] if "else" in clause else ""
            scope, line, maybe = self.given(clause, scope)
            if maybe != bool(other):
                why = "it may be none, so add `else <value of the fact>`" if maybe else "it is never none, so drop `else`"
                raise self.bad(f"`given {clause['name']}`: {why}")
            lines += [f"    {line}", *([f"    if {pyname(clause['name'])} is None:", f"        return {other}"] * maybe)]
        return "\n".join([*lines, f"    return {self.typed(decl, 'expr', want, scope)[1]}", ""])

    # -- one rule
    def hear(self, event: dict[str, str]) -> tuple[Key, dict[str, str]]:
        if "operation" in event:
            name = event["operation"]
            if name in self.p["effects"]:
                raise self.bad(f"{name} is an effect: say how it ended, such as `on {name} ok`")
            if name in self.p["tables"]:
                raise self.bad(f"{name} is a table: write `on new {name} as x` or `on {name}.<field> = <value> as x`")
            return ("operation", name), self.named("operations", name, "operation")["params"]
        if "effect" in event:
            effect = self.named("effects", event["effect"], "effect")
            self.member(event["effect"], event["outcome"], [*effect["outcomes"], "unknown"], "outcome")
            return ("effect", event["effect"], event["outcome"]), effect["params"]
        table = event.get("new") or event["table"]
        fields, scope = self.named("tables", table, "table")["fields"], {event["as"]: f"ref {table}"}
        if "new" in event:
            return ("new", table), scope
        self.member(table, event["field"], fields, "field")
        if "value" not in event:
            return ("field", table, event["field"]), scope
        self.typed(event, "value", parse_type(fields[event["field"]]["type"]), {})
        values = self.constants(event["value"], {}) or ()
        if len(values) != 1:
            raise self.bad(f"`{event['value']}` must be one fixed value; test anything else with `if`")
        return ("field", table, event["field"], *values), scope

    def step(self, name: str, rule: dict[str, Any], event: dict[str, str]) -> Step:
        key, params = self.hear(event)
        scope = {n: parse_type(t) for n, t in params.items()}
        verbs = [act["do"] for act in rule["do"]]
        step = Step(name, key, event.get("as", ""), verbs[:1] in (["refuse"], ["stop"]))
        if len(verbs) > 1 and {*ENDS, "nothing"} & set(verbs):
            raise self.bad(f"`{' and '.join(verbs)}`: refuse, stop and nothing stand alone; use a second rule")
        if step.ends and (key[0] == "effect" or key[0] != "operation" and verbs == ["stop"]):
            hint = "; the effect has happened, but you can report an error with `fail`" if key[0] == "effect" else ""
            raise self.bad(f"`{verbs[0]}` does not work on `{describe(key)}`{hint}")
        lines, pad = [f"def match(db{python(scope)}):", "    out = []"], "    "
        for clause in rule["when"]:
            if "if" in clause:
                lines.append(f"{pad}if {self.typed(clause, 'if', BOOL, scope)[1]}:")
                step.always = False
            elif "for" in clause:
                type_, code = self.typed(clause, "for", None, scope)
                if step.ends:
                    raise self.bad(
                        "a rule that ends the request applies once: use any(...) or `given x = find(...)`, not `for`"
                    )
                if type_[0] != "list":
                    raise self.bad(f"cannot go through {show_type(type_)}" + self.unwrap(type_))
                scope = self.bind(scope, clause["name"], type_[1])
                lines.append(f"{pad}for {pyname(clause['name'])} in {code}:")
                step.always, step.loops = False, True
            else:
                if "else" in clause:
                    raise self.bad("in a rule `given` has no `else`: without a value the rule does not apply")
                scope, line, maybe = self.given(clause, scope)
                lines.append(pad + line)
                if not maybe:
                    continue
                lines.append(f"{pad}if {pyname(clause['name'])} is not None:")
                step.always = False
            pad += "    "
        step.source = "\n".join([*lines, f"{pad}out.append(({''.join(f'{pyname(n)}, ' for n in scope)}))", "    return out"])
        added: set[str] = set()
        for act in rule["do"]:
            self.attempt(self.action, step, act, scope, added)
        return step

    def code(self, holder: Any, key: str, want: Any, scope: dict, added: set[str] = frozenset()) -> tuple[Any, str]:
        """An expression as (type, Python lambda). `added` rows do not exist yet when it runs."""
        type_, code = self.typed(holder, key, want, scope)
        if holder[key] not in added and (early := added.intersection(mentions(parse_expr(holder[key])))):
            raise self.bad(f"`{holder[key]}`: {early.pop()} is only being added, so it cannot be read yet")
        return type_, f"lambda db{python(scope)}: {code}"

    def fields(
        self, act: dict, owner: str, wants: dict[str, str], optional: set[str], scope: dict, added: Any
    ) -> dict[str, str]:
        for name in act["args"]:
            self.member(owner, name, wants, "field")
        if missing := [n for n in wants if n not in act["args"] and n not in optional]:
            raise self.bad(f"{owner} needs {', '.join(missing)}")
        return {n: self.code(act["args"], n, parse_type(t), scope, added)[1] for n, t in wants.items() if n in act["args"]}

    def action(self, step: Step, act: dict[str, Any], scope: dict, added: set[str]) -> None:
        do = act["do"]
        if do == "refuse":
            step.actions.append((do, act["code"]))
        elif do == "fail":
            if step.key[0] != "effect":
                raise self.bad("`fail` reports how an effect ended; to turn something down before that, use `refuse`")
            step.actions.append((do, act["code"]))
        elif do in ("stop", "return"):
            if step.key[0] != "operation":
                raise self.bad("only a rule on an operation can `return`")
            returns = self.p["operations"][step.key[1]].get("returns")
            if bool(returns) != ("value" in act):
                raise self.bad(
                    f"{step.key[1]} returns {returns or 'nothing'}" + ", so write `stop with ...`" * bool(returns)
                )
            code = self.code(act, "value", parse_type(returns), scope)[1] if returns else "lambda *_: None"
            step.actions.append((do, code))
            step.returns |= do == "return"
        elif do == "set":
            type_, row = self.code(act, "row", None, scope)
            if type_[0] != "ref":
                raise self.bad(f"`{act['row']}` is {show_type(type_)}, not a row" + self.unwrap(type_))
            spec, name, sign = self.p["tables"][type_[1]]["fields"], act["field"], act["sign"]
            self.member(type_[1], name, spec, "field")
            if act["row"] in added:
                raise self.bad(f"{act['row']} is only being added: give {name} its value in `add`")
            want = parse_type(spec[name]["type"])
            if act["value"].startswith((f"{act['row']}.{name} + ", f"{act['row']}.{name} - ")) or sign and want != INT:
                raise self.bad("write `+=` or `-=` to change a number by an amount, so that several changes at once add up")
            value = self.code(act, "value", want, scope, added)[1]
            self.now.writes.add(f"{type_[1]}.{name}")
            step.sets.append((f"{type_[1]}.{name}", act))
            step.raises.append((("field", type_[1], name), None if sign else self.constants(act["value"], scope)))
            step.actions.append((do, type_[1], name, sign, row, value))
        elif do == "add":
            table, name = act["table"], act.get("name")
            spec = self.named("tables", table, "table")["fields"]
            types, optional = {n: f["type"] for n, f in spec.items()}, {n for n, f in spec.items() if "default" in f}
            given = self.fields(act, table, types, optional, scope, added)
            self.now.writes |= {f"{table}.*", *(f"{table}.{n}" for n in spec)}
            step.raises.append((("new", table), None))
            for n, f in spec.items():
                step.raises.append((("field", table, n), self.constants(act["args"].get(n) or f["default"], scope)))
            step.actions.append((do, table, name, given))
            if name:
                scope.update(self.bind(scope, name, ("ref", table)))
                added.add(name)
        elif do == "perform":  # after the changes are saved, so added rows can be read
            effect = act["effect"]
            codes = self.fields(act, effect, self.named("effects", effect, "effect")["params"], set(), scope, frozenset())
            self.now.effects.add(effect)
            self.now.writes.add(effect)
            step.performs.append(effect)
            step.actions.append((do, effect, codes))

    # -- which rules meet
    def replacers(self, step: Step) -> list[Step]:
        """The steps that apply instead of this one."""
        return [s for s in self.steps if s.key == step.key and step.rule in self.rules[s.rule]["instead"]]

    def apart(self, a: Step, b: Step) -> bool:
        return a in self.replacers(b) or b in self.replacers(a)

    def ordered(self, a: Step, b: Step) -> bool:
        self.useful.add(frozenset((a.rule, b.rule)))
        return a.rule in self.earlier[b.rule] or b.rule in self.earlier[a.rule] or self.apart(a, b)

    def wave(self, key: Key) -> list[Step]:
        return sorted((s for s in self.steps if s.key == key and not s.ends), key=lambda s: self.rank[s.rule])

    def follow(self, steps: list[Step]) -> list[Step]:
        """These steps, and all that their changes can set off within the same moment."""
        found = list(steps)
        for step in found:
            found += [s for raised in step.raises for s in self.steps if s.hears(*raised) and not s.ends and s not in found]
        return found

    def guards(self, steps: list[Step]) -> list[Step]:
        """The rules that can refuse what these steps do, in the order they are tried."""
        raised = [r for s in self.follow(steps) for r in s.raises]
        return sorted(
            (s for s in self.steps if s.ends and any(s.hears(*r) for r in raised)), key=lambda s: self.rank[s.rule]
        )

    def outcomes(self, effect: str) -> list[Key]:
        return [("effect", effect, o) for o in [*self.p["effects"][effect]["outcomes"], "unknown"]]

    def story(self, name: str) -> list[tuple[str, list[str]]]:
        """Everything that can follow when an operation goes ahead: (event, rules) in order."""
        out: list[tuple[str, list[str]]] = []
        seen: set[Key] = set()

        def go(key: Key, title: str) -> None:
            seen.add(key)
            out.append((title, [s.rule for s in self.wave(key)]))
            steps = self.follow(self.wave(key))
            out.extend((f"In the same change, {describe(s.key)}", [s.rule]) for s in steps[len(out[-1][1]) :])
            if guards := self.guards(steps):
                out.append(("The first of these that applies to the result undoes all of it", [s.rule for s in guards]))
            for effect in [e for s in sorted(steps, key=lambda s: self.rank[s.rule]) for e in s.performs]:
                for then in self.outcomes(effect):
                    if then not in seen:
                        go(then, f"Once all this is saved, {effect} is performed; if {describe(then)}")

        go(("operation", name), "Otherwise all of these, as one change")
        return out

    def rules_of(self, operation: str) -> list[str]:
        rules = [s.rule for s in self.decisions[operation]] + [r for _, rules in self.story(operation) for r in rules]
        return list(dict.fromkeys(rules))

    # -- whether they fit together
    def check_relations(self) -> None:
        edges = {name: set(rule["after"]) for name, rule in self.rules.items()}
        for name, rule in self.rules.items():
            mine = [s for s in self.steps if s.rule == name]
            for other in rule["instead"] + rule["after"] + rule["before"]:
                theirs = [s for s in self.steps if s.rule == other]
                if not theirs:
                    self.about(name, f"unknown rule {other!r}" + self.hint(other, self.rules))
                elif other in rule["before"]:
                    edges[other].add(name)
                elif other in rule["instead"] and not any(a.key == b.key for a in mine for b in theirs):
                    self.about(name, f"cannot apply instead of {other}: they have no event in common")
                elif other in rule["instead"] and any(s.loops for s in mine + theirs):
                    self.about(name, f"`instead of {other}` needs rules without `for`; put the condition into {other}")
        if self.problems:
            return
        order = self.sort({name: set(rule["instead"]) for name, rule in self.rules.items()}, "instead of")
        order = order and self.sort(edges, "after and before")
        self.rank = {name: i for i, name in enumerate(order)}
        for name in order:
            self.earlier[name] = edges[name].union(*(self.earlier[o] for o in edges[name]))

    def sort(self, graph: dict[str, set[str]], words: str) -> list[str]:
        try:
            return list(TopologicalSorter({k: sorted(graph[k]) for k in sorted(graph)}).static_order())
        except CycleError as exc:
            self.about(exc.args[1][0], f"{words} go in a circle: {', '.join(exc.args[1])}")
            return []

    def check_operations(self) -> None:
        for name, decl in self.p["operations"].items():
            self.decisions[name] = self.order_decisions(name)
            steps = self.wave(("operation", name))
            answers = [s for s in steps if s.returns]
            main = [a.rule for a in answers if not any(a in self.replacers(b) for b in answers)]
            if not steps:
                self.about(name, f"nothing happens when it is accepted: write a rule `on {name}` that does something")
            elif "returns" in decl and not (len(main) == 1 and all(a.always for a in answers if a.rule in main)):
                self.about(
                    name, f"exactly one rule must always `return` {decl['returns']}; now: {', '.join(main) or 'none'}"
                )
            for a, b in combinations(answers, 2):
                if len(main) == 1 and not self.apart(a, b):
                    self.about(
                        b.rule, f"{a.rule} may also return a value: say `instead of`, or use `stop with` to end early"
                    )
            for s in [s for a in answers for s in self.replacers(a) if not s.returns and not s.ends]:
                self.about(s.rule, f"it replaces a rule that returns {decl['returns']}, so it must return that too")

    def order_decisions(self, name: str) -> list[Step]:
        """Checks of the request itself come first; anything else has to be said."""
        steps = [s for s in self.steps if s.key == ("operation", name) and s.ends]
        after = {s.rule: self.earlier[s.rule] & {o.rule for o in steps} for s in steps}
        unclear: dict[str, list[str]] = {}
        guards = sorted(self.guards(self.wave(("operation", name))), key=self.steps.index)
        for a, b in [*combinations(steps, 2), *combinations(guards, 2)]:
            if a.rule == b.rule or a.actions == b.actions and a.actions[0][0] == "refuse" or self.ordered(a, b):
                continue
            late, early = (a, b) if self.facts[a.rule].reads else (b, a)
            if a in steps and self.facts[late.rule].reads and not self.facts[early.rule].reads:
                after[late.rule].add(early.rule)
            else:
                unclear.setdefault(b.rule, []).append(a.rule)
        for rule, others in unclear.items():
            also = f"it could end {name} in another way than {', '.join(others)}"
            self.about(rule, f"{also}: say which goes first with `after` or `before`")
        order = self.sort(after, f"decisions on {name}")
        return sorted(steps, key=lambda s: order.index(s.rule)) if order else steps

    def check_moments(self) -> None:
        performed = [e for e in self.p["effects"] if any(e in s.performs for s in self.steps)]
        raised = [r for s in self.steps for r in s.raises] + [(k, None) for e in performed for k in self.outcomes(e)]
        for s in self.steps:
            if s.key[0] != "operation" and not any(s.hears(*r) for r in raised):
                self.about(s.rule, f"never applies: no rule makes `{describe(s.key)}` happen")
        for key in [("operation", o) for o in self.p["operations"]] + [k for e in performed for k in self.outcomes(e)]:
            what, steps = describe(key), sorted(self.follow(self.wave(key)), key=self.steps.index)
            if key[0] == "effect":
                for guard in self.guards(steps):
                    self.about(guard.rule, f"it could refuse what follows `{what}`, when the effect has already happened")
            if not steps:
                self.about(
                    key[1], f"no rule says what follows `{what}`; if nothing does, say so: `rule ... on {what} nothing`"
                )
            for a, b in combinations(steps, 2):
                if a.rule != b.rule and not self.apart(a, b):
                    self.check_pair(a, b, what)
        for name, rule in self.rules.items():
            for other in rule["after"] + rule["before"]:
                if frozenset((name, other)) not in self.useful:
                    self.about(
                        name, f"no order with {other} is needed: they never end one request or perform effects together"
                    )

    def check_pair(self, a: Step, b: Step, what: str) -> None:
        if a.performs and b.performs and not self.ordered(a, b):
            both = f"it and {a.rule} both perform effects when `{what}`"
            self.about(b.rule, f"{both}: say which goes first with `after` or `before`")
        for (where, x), (other, y) in ((x, y) for x in a.sets for y in b.sets):
            same = x["row"] == y["row"]
            if where != other or x["sign"] and y["sign"] or same and x["value"] == y["value"]:
                continue
            if a.always and b.always and same and a.key == b.key:
                self.about(
                    b.rule, f"contradicts {a.rule}, which also sets {x['row']}.{x['field']}: use `instead of {a.rule}`"
                )
            elif not (a.key[:3] == b.key[:3] and a.key != b.key and x["row"] == a.row and y["row"] == b.row):
                note = (
                    f"{a.rule} and {b.rule} may both set {where} when `{what}`; should they disagree, that call is stopped"
                )
                self.notes += [note] * (note not in self.notes)


# -- running ------------------------------------------------------------------


class RuleWorld(World):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.ran: list[str] = []
        self.answers: list[Callable] = []
        self.failed: list[str] = []

    def note(self, rule: str) -> None:
        self.tick()
        self.ran.append(rule)
        self.app.ran.add(rule)


class Engine:
    def __init__(self, woven: Weaver, names: dict[str, Any]) -> None:
        def link(part: Any) -> Any:
            if isinstance(part, dict):
                return {k: link(v) for k, v in part.items()}
            return eval(part, names) if isinstance(part, str) and part.startswith("lambda ") else part

        self.woven = woven
        self.on: dict[Key, list[Step]] = {}
        self.guards: dict[Key, list[Step]] = {}
        for step in sorted(woven.steps, key=lambda s: woven.rank[s.rule]):
            scope: dict[str, Any] = {}
            exec(compile(step.source, f"<rule {step.rule}>", "exec"), names, scope)  # noqa: S102 - our own output
            step.match = scope["match"]
            step.actions = [tuple(map(link, act)) for act in step.actions]
            (self.guards if step.ends else self.on).setdefault(step.key, []).append(step)
        self.instead = {id(s): woven.replacers(s) for s in woven.steps}

    def applies(self, db: RuleWorld, step: Step, values: tuple) -> list[tuple]:
        found = step.match(db, *values)
        return [] if found and any(s.match(db, *values) for s in self.instead[id(step)]) else found

    def operation(self, name: str) -> Callable:
        params = list(self.woven.p["operations"][name]["params"])

        def body(db: RuleWorld, **args: Any) -> Any:
            db.app.last = db.ran
            values = tuple(args[p] for p in params)
            for step in self.woven.decisions[name]:
                if found := self.applies(db, step, values):
                    db.note(step.rule)
                    kind, result = step.actions[0]
                    if kind == "refuse":
                        raise Fail(result)
                    return result(db, *found[0])
            self.moment(db, [(("operation", name), values)])
            if db.failed:
                db._saved = copy_state(db.state)  # an error about an effect undoes nothing
                raise Fail(db.failed[0])
            return db.answers[0]() if db.answers else None

        return body

    def moment(self, db: RuleWorld, events: list[tuple[Key, tuple]]) -> None:
        #: (row, field) -> the rule that decided its value, and whether others may still add to it
        given: dict[tuple[str, str], tuple[str, bool]] = {}
        performs: list[tuple[int, str, dict, tuple]] = []
        guards: list[tuple[Step, tuple]] = []
        while events:
            wave = []
            for key, values in events:
                guards += [(step, values) for step in self.guards.get(key, ()) if key[0] != "operation"]
                for step in self.on.get(key, ()):
                    if found := self.applies(db, step, values):
                        wave += [(step, v) for v in found]
                        if key[0] == "field":  # acted on, so it can no longer change
                            given[values[0], key[2]] = (given.get((values[0], key[2]), ("its default",))[0], False)
            events = self.change(db, wave, given, performs)
        for step, values in sorted(guards, key=lambda g: self.woven.rank[g[0].rule]):
            if self.applies(db, step, values):
                db.note(step.rule)
                raise Fail(step.actions[0][1])
        performs.sort(key=lambda p: p[0])
        calls = [(effect, {k: code(db, *values) for k, code in codes.items()}) for _, effect, codes, values in performs]
        for effect, args in calls:
            self.moment(db, [(("effect", effect, db.perform(effect, **args)), tuple(args.values()))])

    def change(self, db: RuleWorld, wave: list, given: dict, performs: list) -> list[tuple[Key, tuple]]:
        """Work out every change from the state as it is, then make them all."""
        adds, sets, counts = [], [], Counter()
        for step, values in wave:
            db.note(step.rule)
            for kind, *act in step.actions:
                if kind == "add":
                    table, name, codes = act
                    counts[table] += 1
                    row = f"{table}-{len(db.rows(table)) + counts[table]}"
                    adds.append((step.rule, table, row, {k: code(db, *values) for k, code in codes.items()}))
                    values += (row,) if name else ()
                elif kind == "set":
                    *what, row, code = act
                    sets.append((step.rule, *what, row(db, *values), code(db, *values)))
                elif kind == "perform":
                    performs.append((self.woven.rank[step.rule], *act, values))
                elif kind == "return":
                    db.answers.append(lambda code=act[0], values=values: code(db, *values))
                elif kind == "fail":
                    db.failed.append(act[0])
        events: list[tuple[Key, tuple]] = []
        changed: dict[tuple[str, str, str], None] = {}
        for rule, table, row, fields in adds:
            assert db.insert(table, **fields) == row
            events.append((("new", table), (row,)))
            changed.update({(table, row, f): None for f in db.app.tables[table]})
            given.update({(row, f): (rule, False) for f in fields})
        for rule, table, name, sign, row, value in sets:
            old = db.read(table, row, name)
            if sign:
                value = old + value if sign == "+" else old - value
            other, open_ = given.get((row, name), ("", True))
            if value != old and other and not (sign and open_):
                raise Violation("contradiction", f"{row}.{name} is {old} by {other}, but {value} by {rule}, in one moment")
            given[row, name] = (rule, bool(sign) and open_)
            if value != old:
                try:
                    db.write(table, row, name, value)
                except Violation as exc:
                    raise Violation(exc.name, f"{exc.detail} by {rule}") from None
                changed[table, row, name] = None
        for table, row, name in changed:
            key = ("field", table, name)
            events += [(key, (row,)), ((*key, db.read(table, row, name)), (row,))]
        return [event for event in events if event[0] in self.on or event[0] in self.guards]


def explained(name: str, holds: Callable) -> Callable:
    def check(db: RuleWorld) -> bool:
        if not holds(db):
            raise Violation(name, f"after {', '.join(db.ran)}" if db.ran else "")
        return True

    return check


def read(source: str) -> list[Declaration]:
    try:
        return RuleParser(source).declarations()
    except SyntaxProblem as exc:
        raise ProgramProblem(f"syntax error: {exc}") from None


def compile_source(source: str) -> tuple[App, Weaver]:
    woven = Weaver(read(source))
    if woven.problems:
        raise ProgramProblem("\n".join(dict.fromkeys(map(str, woven.problems))))
    names: dict[str, Any] = {}
    exec(compile(woven.source, "<rules>", "exec"), names)  # noqa: S102 - our own output
    engine, p = Engine(woven, names), woven.p

    def fact(name: str, params: dict[str, str]) -> Callable:
        return lambda db, **args: names[f"f_{name}"](db, *(args[p] for p in params))

    app = App(
        tables=names["TABLES"],
        effects=names["EFFECTS"],
        operations={n: (d["params"], engine.operation(n)) for n, d in p["operations"].items()},
        functions={n: (d["params"], fact(n, d["params"])) for n, d in p["functions"].items()},
        invariants={n: explained(n, names[f"i_{n}"]) for n in p["invariants"]},
        schema=names["SCHEMA"],
        flows={key: frozenset(pairs) for key, pairs in names["FLOWS"].items()},
        world=RuleWorld,
    )
    app.ran, app.last = set(), []  # type: ignore[attr-defined]
    return app, woven


def load(directory: str | Path) -> App:
    path = Path(directory) / FILE
    if not path.exists():
        raise ProgramProblem(f"there is no {path}")
    return compile_source(path.read_text())[0]

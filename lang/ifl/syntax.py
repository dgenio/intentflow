"""The canonical program graph, and its projection to and from text.

A program is a JSON-serialisable graph. Declarations have a name and an id that
survives renaming; every statement has an id that survives edits elsewhere.
Expressions are stored as canonical text, because they are short and models read
them well, and are parsed to trees whenever they are used.

`parse_program` and `print_program` are inverses up to layout. The text form
drops only ids, which are assigned again on parsing.
"""

from __future__ import annotations

import re
from textwrap import dedent
from textwrap import indent as shift
from typing import Any, Callable, Iterable, Iterator

from .values import parse_type, show_type

Program = dict[str, dict[str, Any]]
Expr = tuple
Stmt = dict[str, Any]

KINDS = ("enums", "records", "tables", "effects", "functions", "operations", "invariants", "laws")
WORDS = {
    "enum": "enums", "record": "records", "table": "tables", "effect": "effects", "fn": "functions",
    "operation": "operations", "invariant": "invariants", "law": "laws",
}  # fmt: skip
RESERVED = {
    "let", "var", "if", "then", "else", "for", "in", "where", "by", "desc", "while", "match", "return", "fail", "require",
    "break", "continue", "perform", "call", "insert", "and", "or", "not", "implies", "all", "true", "false", "none", "some",
    "unknown", "emit", *WORDS,
}  # fmt: skip
AGGREGATES = ("count", "sum", "any", "find", "min", "max")

_TOKEN = re.compile(
    r'(?P<ws>[ \t\r]+)|(?P<comment>#[^\n]*)|(?P<nl>\n)|(?P<int>\d+)|(?P<str>"(?:[^"\\\n]|\\.)*")'
    r"|(?P<name>[A-Za-z_]\w*)|(?P<op>->|==|!=|<=|>=|\?\?|[{}()\[\]:,.;<>=+\-*/%|?$])|(?P<bad>.)"
)
_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
_COMPARE = ("==", "!=", "<", "<=", ">", ">=")


class SyntaxProblem(Exception):
    def __init__(self, message: str, line: int) -> None:
        super().__init__(f"line {line}: {message}")
        self.message, self.line = message, line


def tokenize(source: str) -> list[tuple[str, str, int, int]]:
    """(kind, text, line, offset). Line ends and comments inside ( ) and [ ] do not count."""
    tokens, line, depth = [], 1, 0
    for match in _TOKEN.finditer(source):
        kind, text = match.lastgroup, match.group()
        if kind == "bad":
            raise SyntaxProblem(f"unexpected character {text!r}", line)
        if kind == "op":
            depth += {"(": 1, "[": 1, ")": -1, "]": -1}.get(text, 0)
        if kind == "nl":
            if depth <= 0:
                tokens.append(("nl", "\n", line, match.start()))
            line += 1
        elif kind != "ws" and (kind != "comment" or depth <= 0):
            tokens.append((kind, text, line, match.start()))
    end = len(source)
    return [*tokens, ("nl", "\n", line, end), ("end", "", line, end), ("end", "", line, end)]


class Parser:
    def __init__(self, source: str, taken: Iterable[str] = ()) -> None:
        self.source, self.tokens = source, tokenize(source)
        self.i = 0
        self.notes: list[str] = []
        self.head = False  #: between `for`, `if`, `while` or `match` and its block
        #: names in use in the routine being parsed: those from outside this text, and where its body starts
        self.taken, self.start = set(taken), 0

    # -- tokens
    @property
    def tok(self) -> tuple[str, str, int, int]:
        return self.tokens[self.i]

    @property
    def line(self) -> int:
        return self.tok[2]

    def skip(self) -> None:
        """Skip blank lines, keeping comments for the next node."""
        while self.tok[0] in ("nl", "comment") or self.tok[1] == ";":
            if self.tok[0] == "comment":
                self.notes.append(self.tok[1][1:].strip())
            self.i += 1

    def wrap(self) -> None:
        """Allow a line break here."""
        while self.tok[0] in ("nl", "comment"):
            self.i += 1

    def take_notes(self) -> str:
        notes, self.notes = " ".join(self.notes), []
        return notes

    def peek(self, *texts: str) -> bool:
        return self.tok[0] in ("name", "op") and self.tok[1] in texts

    def accept(self, text: str) -> bool:
        if self.peek(text):
            self.i += 1
            return True
        return False

    def error(self, message: str) -> SyntaxProblem:
        return SyntaxProblem(message, self.line)

    def expect(self, text: str) -> None:
        if not self.accept(text):
            raise self.error(f"expected {text!r}, found {self.found()}")

    def found(self) -> str:
        return {"nl": "end of line", "end": "end of file"}.get(self.tok[0], repr(self.tok[1]))

    def name(self, what: str = "a name") -> str:
        kind, text, _, _ = self.tok
        if kind != "name":
            raise self.error(f"expected {what}, found {self.found()}")
        if text in RESERVED and what not in ("an outcome", "a variant"):
            raise self.error(f"{text!r} is a reserved word and cannot be {what}")
        self.i += 1
        return text

    def end_line(self) -> None:
        if self.tok[0] == "comment":
            self.notes.append(self.tok[1][1:].strip())
            self.i += 1
        if self.tok[0] not in ("nl", "end") and not self.peek("}", ";"):
            raise self.error(f"expected end of statement, found {self.found()}")

    def items(self, close: str, item: Any) -> list[Any]:
        """Comma- or newline-separated items up to a closing token."""
        out = []
        while True:
            self.wrap()
            if self.accept(close):
                return out
            out.append(item())
            self.separator(close)

    def separator(self, close: str) -> None:
        start = self.i
        self.wrap()
        if not (self.accept(",") or self.i > start or self.peek(close)):
            raise self.error(f"expected ',' or {close!r}, found {self.found()}")

    def once(self, items: Iterable[tuple]) -> list[tuple]:
        """Items that start with a name, or with the key of a map. (Two equal keys are
        constants: a key that uses a variable contains its position.)"""
        out: dict[Any, tuple] = {}
        for item in items:
            if item[0] in out:
                raise self.error(f"{item[0] if isinstance(item[0], str) else show(item[0])} is given twice")
            out[item[0]] = item
        return list(out.values())

    # -- expressions, loosest binding first
    def expr(self) -> Expr:
        self.wrap()
        if self.accept("if"):
            cond = self.expr()
            self.expect("then")
            yes = self.expr()
            self.wrap()
            self.expect("else")
            return ("if", cond, yes, self.expr())
        left = self.disjunction()
        if self.accept("implies"):
            return ("bin", "implies", left, self.expr())
        return left

    def chain(self, ops: tuple[str, ...], below: Any) -> Expr:
        left = below()
        while self.peek(*ops) and self.tokens[self.i + 1][1] != "=":  # `x += 1` is a statement
            op = self.tok[1]
            self.i += 1
            self.wrap()
            left = ("bin", op, left, below())
        return left

    def disjunction(self) -> Expr:
        left = self.chain(("or",), lambda: self.chain(("and",), self.negation))
        return ("or_else", left, self.disjunction()) if self.accept("??") else left

    def quantifier(self) -> Expr:
        """`all x in xs [where c]: body`, or the same in parentheses"""
        closed = self.accept("(")
        var = self.name()
        self.expect("in")
        source = self.disjunction()
        cond = self.disjunction() if self.accept("where") else None
        self.expect(":")
        body = self.expr()
        if closed:
            self.wrap()
            self.expect(")")
        return ("all", var, source, ("bin", "implies", cond, body) if cond else body)

    def negation(self) -> Expr:
        if self.accept("not"):
            return ("not", self.negation())
        if self.accept("all"):
            return self.quantifier()
        left = self.additive()
        if self.peek(*_COMPARE):
            op = self.tok[1]
            self.i += 1
            self.wrap()
            return ("bin", op, left, self.additive())
        if self.accept("in"):
            return ("in", left, self.additive())
        if self.peek("not") and self.tokens[self.i + 1][1] == "in":
            self.i += 2
            return ("not", ("in", left, self.additive()))
        return left

    def additive(self) -> Expr:
        return self.chain(("+", "-"), lambda: self.chain(("*", "/", "%"), self.unary))

    def unary(self) -> Expr:
        if self.accept("-"):
            return ("neg", self.unary())
        return self.postfix()

    def postfix(self) -> Expr:
        node = self.atom()
        while True:
            if self.accept("."):
                pos = self.tok[3]
                node = ("field", node, self.name("a field"), pos)
            elif self.accept("["):
                node = ("index", node, self.expr())
                self.wrap()
                self.expect("]")
            else:
                return node

    def atom(self) -> Expr:
        kind, text, line, pos = self.tok
        if self.accept("("):
            node = self.expr()
            self.wrap()
            self.expect(")")
            return node
        if self.accept("["):
            return self.list()
        if self.accept("{"):
            return self.map()
        if self.accept("?"):
            return ("hole", self.name("a name for the open decision"), pos)
        self.i += 1
        if kind == "int":
            return ("int", int(text))
        if kind == "str":
            return ("text", re.sub(r"\\(.)", lambda m: _ESCAPES.get(m[1], m[0]), text[1:-1]))
        if kind == "name":
            if text in ("true", "false"):
                return ("bool", text == "true")
            if text == "none":
                return ("none",)
            if text not in RESERVED:
                if self.accept("("):
                    return self.aggregate(text, pos) if text in AGGREGATES else self.applied(text, pos)
                if text[0].isupper() and self.peek("{") and not (self.head and self.starts_block()):
                    self.i += 1
                    return ("record", text, tuple(self.once(self.items("}", self.pair))), pos)
                return ("name", text, pos)
        self.i -= 1
        raise SyntaxProblem(f"expected an expression, found {self.found()}", line)

    def starts_block(self) -> bool:
        """After `for x in Shelf`, a `{` begins the body, unless fields follow as in `Point { x: 1 }`."""
        following = [t[1] for t in self.tokens[self.i + 1 : self.i + 9] if t[0] not in ("nl", "comment")]
        return following[1:2] != [":"]

    def pair(self) -> tuple[str, Expr, int]:
        pos, key = self.tok[3], self.name("a field")
        if not (self.accept(":") or self.accept("=")):
            raise self.error(f"fields and arguments are named: write {key}: <value>")
        return key, self.expr(), pos

    def applied(self, name: str, pos: int) -> Expr:
        return ("call", name, tuple(self.items(")", self.expr)), pos)

    def tail(self) -> tuple[str, Expr, Expr | None]:
        """`x in xs [where cond]`"""
        var = self.name()
        self.expect("in")
        source = self.disjunction()
        self.wrap()
        return var, source, self.expr() if self.accept("where") else None

    def aggregate(self, kind: str, pos: int) -> Expr:
        self.wrap()
        value = None
        if kind in ("sum", "min", "max"):
            value = self.expr()
            if self.peek(",") and kind != "sum":
                self.i += 1
                return ("call", kind, (value, *self.items(")", self.expr)), pos)
            self.wrap()
            self.expect("for")
        elif self.tokens[self.i + 1][1] != "in":
            raise self.error(f"write `{kind}(x in xs where <condition>)`" + (" or `len(xs)`" if kind == "count" else ""))
        var, source, cond = self.tail()
        self.wrap()
        self.expect(")")
        return (kind, var, source, cond, value)

    def list(self) -> Expr:
        self.wrap()
        if self.accept("]"):
            return ("list", ())
        first = self.expr()
        self.wrap()
        if self.accept("for"):
            var, source, cond = self.tail()
            keys = [self.sort_key()] if self.accept("by") else []
            while keys and self.accept(","):
                self.wrap()
                keys.append(self.sort_key())
            self.wrap()
            self.expect("]")
            return ("each", first, var, source, cond, tuple(keys))
        self.separator("]")
        return ("list", (first, *self.items("]", self.expr)))

    def sort_key(self) -> tuple[Expr, bool]:
        return self.disjunction(), self.accept("desc")

    def map(self) -> Expr:
        def pair() -> tuple[Expr, Expr]:
            key = self.expr()
            self.expect(":")
            return key, self.expr()

        self.wrap()
        if self.accept("}"):
            return ("map", ())
        first, end = pair(), self.i
        self.wrap()
        if self.accept("for"):
            tail = self.tail()
            self.wrap()
            self.expect("}")
            return ("map_each", *first, *tail)
        self.i = end
        self.separator("}")
        return ("map", tuple(self.once([first, *self.items("}", pair)])))

    def type(self) -> str:
        """Collect a type's tokens; `values.parse_type` does the parsing."""
        start, depth = self.i, 0
        while depth or not (self.tok[0] in ("nl", "end", "comment") or self.peek(",", ")", "=", "}", "]", "{") and self.i > start):
            if self.tok[0] in ("nl", "end"):
                break
            depth += self.peek("[", "{") - self.peek("]", "}")
            was_ref = self.peek("ref")
            self.i += 1
            if not depth and not was_ref and not self.peek("?"):
                break
        text = " ".join(t[1] for t in self.tokens[start : self.i])
        try:
            return show_type(parse_type(text))
        except ValueError:
            raise SyntaxProblem(f"expected a type, found {text or self.found()!r}", self.tokens[start][2]) from None

    # -- statements
    def block(self) -> list[Stmt]:
        self.expect("{")
        body: list[Stmt] = []
        while True:
            self.skip()
            if self.accept("}"):
                self.notes = []
                return body
            if self.tok[0] == "end":
                raise self.error("missing '}'")
            note, line = self.take_notes(), self.line
            short = self.peek("return") and self.tokens[self.i + 1][1] in ("insert", "call")
            self.i += short
            stmt = {"line": line, **self.statement()}
            if note:
                stmt["note"] = note
            body.append(stmt)
            if short:  # `return insert ...` is `let result = insert ...`, `return result`
                stmt["name"] = self.fresh("result")
                body.append({"line": line, "do": "return", "value": stmt["name"]})
            self.end_line()

    def fresh(self, name: str) -> str:
        used = self.taken | {token[1] for token in self.tokens[self.start : self.i]}
        return next(n for n in (name, *(f"{name}{i}" for i in range(2, len(used) + 3))) if n not in used)

    def value(self) -> str:
        return show(self.expr())

    def heading(self, parse: Callable[[], Any]) -> Any:
        """What stands between `for`, `if`, `while` or `match` and its block."""
        self.head = True
        try:
            return parse()
        finally:
            self.head = False

    def args(self) -> dict[str, str]:
        self.expect("(")
        return {key: show(value) for key, value, _ in self.once(self.items(")", self.pair))}

    def statement(self) -> Stmt:
        line = self.line
        if self.peek("let", "var"):
            word = self.tok[1]
            self.i += 1
            stmt: Stmt = {"do": word, "name": self.name()}
            if self.accept(":"):
                stmt["type"] = self.type()
            self.expect("=")
            if word == "let" and self.peek("insert", "call"):
                return {**self.statement(), "name": stmt["name"]}
            stmt["value"] = self.value()
            if word == "let" and self.accept("else"):
                self.accept("fail")
                stmt["else"] = self.name("an error code")
            return stmt
        if self.accept("insert"):
            table = self.name("a table")
            self.expect("{")
            return {"do": "insert", "table": table, "values": {k: show(v) for k, v, _ in self.once(self.items("}", self.pair))}}
        if self.accept("call"):
            return {"do": "call", "op": self.name("an operation"), "args": self.args()}
        if self.accept("require"):
            cond = self.value()
            self.wrap()
            self.expect("else")
            self.accept("fail")
            return {"do": "require", "cond": cond, "else": self.name("an error code")}
        if self.accept("if"):
            return self.conditional()
        if self.accept("for"):
            var, source, cond = self.heading(self.tail)
            stmt = {"do": "for", "name": var, "source": show(source)}
            return {**stmt, **({"where": show(cond)} if cond else {}), "body": self.block()}
        if self.accept("while"):
            return {"do": "while", "cond": self.heading(self.value), "body": self.block()}
        if self.accept("match"):
            return {"do": "match", "value": self.heading(self.value), "cases": self.cases("a variant")}
        if self.accept("perform"):
            effect = self.name("an effect")
            return {"do": "perform", "effect": effect, "args": self.args(), "cases": self.cases("an outcome")}
        if self.accept("return"):
            if self.tok[0] in ("nl", "end", "comment") or self.peek("}"):
                return {"do": "return"}
            return {"do": "return", "value": self.value()}
        if self.accept("fail"):
            return {"do": "fail", "code": self.name("an error code")}
        if self.accept("emit"):
            return self.emit()
        if self.peek("break", "continue"):
            self.i += 1
            return {"do": self.tokens[self.i - 1][1]}
        target = self.expr()
        if target[0] == "hole" and not self.peek("="):
            return {"do": "hole", "name": target[1]}
        step = self.peek("+", "-", "*") and self.tokens[self.i + 1][1] == "=" and self.tok[1]
        self.i += bool(step)
        if not self.accept("="):
            hint = " (use `call name(arg: value)` to run an operation)" if target[0] == "call" else ""
            raise SyntaxProblem(f"`{show(target)}` is an expression, not a statement{hint}", line)
        value = self.expr()
        if step:  # `x += 1` is `x = x + 1`
            value = ("bin", step, target, value)
        if target[0] == "index":  # `m[k] = v` is `m = put(m, k, v)`
            target, value = target[1], ("call", "put", (target[1], target[2], value), target[2][-1] if target[2] else 0)
        if target[0] == "name":
            return {"do": "assign", "name": target[1], "value": show(value)}
        if target[0] == "field":
            return {"do": "set", "row": show(target[1]), "field": target[2], "value": show(value)}
        raise SyntaxProblem("only a `var`, a row's field, or one entry of either can be assigned", line)

    def emit(self) -> Stmt:
        """`emit EDIT` or `emit EDIT { code }`. Both are kept as text with `$` splices."""
        start, line = self.tok[3], self.line
        while self.tok[0] not in ("nl", "end") and self.tok[2] == line:
            self.i += 1
        head = self.source[start : self.tok[3]].strip()
        if not head.endswith("{"):
            return {"do": "emit", "head": head}
        start, depth = self.tok[3], 1
        while depth:
            if self.tok[0] == "end":
                raise SyntaxProblem("missing '}' after emit", line)
            depth += self.peek("{") - self.peek("}")
            self.i += 1
        return {"do": "emit", "head": head[:-1].strip(), "text": dedent(self.source[start : self.tokens[self.i - 1][3]]).strip()}

    def cases(self, what: str) -> list[dict[str, Any]]:
        self.expect("{")
        out: list[dict[str, Any]] = []
        while True:
            self.skip()
            if self.accept("}"):
                return out
            if out and out[-1]["case"] == "else":
                raise self.error("`else` must be the last case")
            if self.peek("else") and what == "an outcome":
                raise self.error("`perform` has no `else`: write out every outcome, and `unknown`")
            case: dict[str, Any] = {"case": self.name(what)}
            if case["case"] != "else" and self.accept("("):
                case["binds"] = self.items(")", self.name)
            self.accept("->")
            out.append({**case, "body": self.block()})
            self.accept(",")

    def conditional(self) -> Stmt:
        stmt: Stmt = {"do": "if", "cond": self.heading(self.value), "then": self.block(), "else": []}
        mark = self.i
        self.skip()
        if self.accept("else"):
            line = self.line
            stmt["else"] = [{"line": line, **self.conditional()}] if self.accept("if") else self.block()
        else:
            self.i, self.notes = mark, []
        return stmt

    # -- declarations
    def typed(self) -> tuple[str, str]:
        name = self.name()
        self.expect(":")
        return name, self.type()

    def params(self) -> dict[str, str]:
        self.expect("(")
        return dict(self.once(self.items(")", self.typed)))

    def alternatives(self, separator: str, what: str) -> list[str]:
        out = [self.name(what)]
        while self.accept(separator):
            self.wrap()
            out.append(self.name(what))
        return out

    def declaration(self) -> tuple[str, str, dict[str, Any]]:
        internal = self.accept("internal")
        word = self.tok[1]
        if word not in WORDS or (internal and word != "operation"):
            raise self.error(f"expected {', '.join(WORDS)}; found {self.found()}")
        self.i += 1
        kind, name = WORDS[word], self.name()
        if word == "enum":
            self.expect("{")
            return kind, name, {"variants": dict(self.once(self.items("}", self.variant)))}
        if word == "record":
            self.expect("{")
            return kind, name, {"fields": dict(self.once(self.items("}", self.typed)))}
        if word == "table":
            return kind, name, self.table()
        if word == "invariant":
            self.expect(":")
            return kind, name, {"expr": self.value()}
        decl: dict[str, Any] = {"params": self.params()}
        if word == "law":
            self.wrap()
            if self.accept("where"):
                decl["where"] = self.value()
            self.expect(":")
            return kind, name, {**decl, "expr": self.value()}
        if word == "effect":
            self.expect("->")
            return kind, name, {**decl, "outcomes": self.alternatives("|", "an outcome")}
        if self.accept("->"):
            decl["returns"] = self.type()
        if internal:
            decl["internal"] = True
        while True:
            self.wrap()
            if word == "operation" and self.accept("can"):
                decl["can"] = self.alternatives(",", "an effect")
            elif self.accept("ensures"):
                decl.setdefault("ensures", []).append(self.value())
            else:
                self.taken, self.start = set(decl["params"]), self.i
                return kind, name, {**decl, "body": self.block()}

    def variant(self) -> tuple[str, dict[str, str]]:
        name = self.name()
        return name, self.params() if self.peek("(") else {}

    def table(self) -> dict[str, Any]:
        self.expect("{")
        fields: dict[str, Any] = {}
        flows: dict[str, list[list[str]]] = {}
        while True:
            self.skip()
            if self.accept("}"):
                self.notes = []
                return {"fields": fields, "flows": flows} if flows else {"fields": fields}
            name = self.name("a field")
            if name == "flow" and not self.peek(":"):
                field = self.name("a field")
                self.expect(":")
                pairs = flows.setdefault(field, [])
                while True:
                    self.skip()
                    old = self.name("a state")
                    self.expect("->")
                    pairs += [[old, new] for new in self.alternatives("|", "a state")]
                    if not self.accept(","):
                        break
                continue
            if name in fields:
                raise self.error(f"field {name} is declared twice")
            self.expect(":")
            fields[name] = {"type": self.type()}
            if self.accept("="):
                fields[name]["default"] = self.value()
            self.accept(",")


def parse_expr(text: str) -> Expr:
    parser = Parser(text)
    node = parser.expr()
    parser.skip()
    if parser.tok[0] != "end":
        raise parser.error(f"unexpected {parser.found()} after `{show(node)}`")
    return node


def parse_statements(text: str, taken: Iterable[str] = ()) -> list[Stmt]:
    """`taken`: the names that the routine around them already uses."""
    parser = Parser("{\n" + text + "\n}", taken)
    out = parser.block()
    if parser.tok[0] not in ("nl", "end"):
        raise parser.error(f"unexpected {parser.found()}")
    for stmt in walk(out):
        stmt.pop("line", None)
    return out


def parse_declarations(text: str) -> list[tuple[str, str, dict[str, Any]]]:
    parser, out = Parser(text), []
    while True:
        parser.skip()
        if parser.tok[0] == "end":
            return out
        note, line = parser.take_notes(), parser.line
        kind, name, decl = parser.declaration()
        parser.end_line()
        out.append((kind, name, {**({"doc": note} if note else {}), **decl, "line": line}))


def empty_program() -> Program:
    return {kind: {} for kind in KINDS}


def parse_program(text: str) -> Program:
    program = empty_program()
    for kind, name, decl in parse_declarations(text):
        if any(name in program[k] for k in KINDS):
            raise SyntaxProblem(f"{name} is declared twice", decl["line"])
        program[kind][name] = decl
    assign_ids(program)
    return program


# -- statements as a tree, and ids --------------------------------------------


def blocks(stmt: Stmt) -> dict[str, list[Stmt]]:
    """The nested blocks of a statement by branch name."""
    do = stmt["do"]
    if do == "if":
        return {"then": stmt["then"], "else": stmt["else"]}
    if do in ("for", "while"):
        return {"body": stmt["body"]}
    return {case["case"]: case["body"] for case in stmt.get("cases", ())}


def walk(body: list[Stmt]) -> Iterator[Stmt]:
    for stmt in body:
        yield stmt
        for block in blocks(stmt).values():
            yield from walk(block)


def assign_ids(program: Program) -> None:
    """Give new nodes ids. Existing ids never change and are never reused."""
    decls = [d for kind in KINDS for d in program[kind].values()]
    top = max([int(d["id"][1:]) for d in decls if "id" in d], default=0)
    top = max(top, program.get("last", 0))  # type: ignore[type-var]
    for decl in decls:
        if "id" not in decl:
            top += 1
            decl["id"] = f"d{top}"
        for stmt in walk(decl.get("body", [])):
            if "id" not in stmt:
                decl["last"] = decl.get("last", 0) + 1
                stmt["id"] = f"s{decl['last']}"
    program["last"] = top  # type: ignore[assignment]


def strip(node: Any) -> Any:
    """Content without ids and source positions: what a program means and says."""
    if isinstance(node, dict):
        return {k: strip(v) for k, v in node.items() if k not in ("line", "id", "last")}
    return [strip(v) for v in node] if isinstance(node, list) else node


# -- printing -----------------------------------------------------------------

#: `??` is 2: as in other languages, `a ?? b + 1` means `a ?? (b + 1)`
_LEVEL = {"implies": 1, "or": 3, "and": 4, **dict.fromkeys(_COMPARE, 6), "+": 7, "-": 7, "*": 8, "/": 8, "%": 8}


def show(node: Expr, outer: int = 0) -> str:
    kind = node[0]
    level = 11
    if kind == "bin":
        op, left, right = node[1:]
        level = _LEVEL[op]
        # comparisons do not chain; `implies` groups to the right, the rest left
        sides = (level + 1, level) if op == "implies" else (level + (level == 6), level + 1)
        text = f"{show(left, sides[0])} {op} {show(right, sides[1])}"
    elif kind == "if":
        level, text = 1, f"if {show(node[1])} then {show(node[2])} else {show(node[3])}"
    elif kind == "all":
        level, text = 1, f"all {node[1]} in {show(node[2], 2)}: {show(node[3])}"
    elif kind == "not":
        level, text = 5, f"not {show(node[1], 5)}"
        if node[1][0] == "in":
            level, text = 6, f"{show(node[1][1], 7)} not in {show(node[1][2], 7)}"
    elif kind == "in":
        level, text = 6, f"{show(node[1], 7)} in {show(node[2], 7)}"
    elif kind == "hole":
        text = f"?{node[1]}"
    elif kind == "neg":
        level, text = 9, f"-{show(node[1], 9)}"
    elif kind == "or_else":
        level, text = 2, f"{show(node[1], 3)} ?? {show(node[2], 2)}"
    elif kind == "field":
        text = f"{show(node[1], 10)}.{node[2]}"
    elif kind == "index":
        text = f"{show(node[1], 10)}[{show(node[2])}]"
    elif kind == "call":
        text = f"{node[1]}({', '.join(show(n) for n in node[2])})"
    elif kind == "record":
        text = f"{node[1]} {{ {', '.join(f'{k}: {show(v)}' for k, v, _ in node[2])} }}"
    elif kind == "list":
        text = f"[{', '.join(show(n) for n in node[1])}]"
    elif kind == "map":
        text = f"{{{', '.join(f'{show(k, 2)}: {show(v)}' for k, v in node[1])}}}"
    elif kind == "each":
        _, value, var, source, cond, keys = node
        by = " by " + ", ".join(show(key, 2) + " desc" * desc for key, desc in keys) if keys else ""
        text = f"[{show(value)} for {_tail(var, source, cond, 2 if keys else 0)}{by}]"
    elif kind == "map_each":
        _, key, value, var, source, cond = node
        text = f"{{{show(key, 2)}: {show(value)} for {_tail(var, source, cond)}}}"
    elif kind in AGGREGATES:
        _, var, source, cond, value = node
        text = f"{kind}({f'{show(value)} for ' if value else ''}{_tail(var, source, cond)})"
    elif kind == "text":
        escaped = re.sub(r'[\\"]', lambda m: "\\" + m[0], node[1]).replace("\n", "\\n").replace("\t", "\\t")
        text = f'"{escaped}"'
    else:
        text = {"bool": lambda: str(node[1]).lower(), "none": lambda: "none"}.get(kind, lambda: str(node[1]))()
    return f"({text})" if level < outer else text


def splices(text: str) -> list[str | tuple[Expr, int]]:
    """A template as literal text and (expression, offset) pairs: `$name` or `$(expr)`."""
    parts: list[str | tuple[Expr, int]] = []
    at = 0
    while (found := text.find("$", at)) >= 0:
        parts.append(text[at:found])
        if name := re.compile(r"[A-Za-z_]\w*").match(text, found + 1):
            start, at = found + 1, name.end()
            inner = name[0]
        elif text[found + 1 : found + 2] == "(":
            start = at = found + 2
            depth = 1
            while depth and at < len(text):
                depth += {"(": 1, ")": -1}.get(text[at], 0)
                at += 1
            inner = text[start : at - 1]
        else:
            raise SyntaxProblem("write $name or $(expression) for a value inside emitted code", 0)
        parts.append((parse_expr(inner), start))
    return [*parts, text[at:]]


def holes_in(node: Any) -> bool:
    return isinstance(node, tuple) and (node[:1] == ("hole",) or any(map(holes_in, node)))


def _tail(var: str, source: Expr, cond: Expr | None, outer: int = 0) -> str:
    return f"{var} in {show(source, 2)}" + (f" where {show(cond, outer)}" if cond else "")


def _pairs(values: dict[str, str]) -> str:
    return ", ".join(f"{k}: {v}" for k, v in values.items())


def print_statement(stmt: Stmt) -> str:
    """The first line of a statement, without the blocks under it."""
    do = stmt["do"]
    if do in ("assign", "set") and stmt["value"].startswith("put("):
        target = stmt["name"] if do == "assign" else f"{stmt['row']}.{stmt['field']}"
        value = parse_expr(stmt["value"])
        if value[:2] == ("call", "put") and len(value[2]) == 3 and show(value[2][0]) == target:
            return f"{target}[{show(value[2][1])}] = {show(value[2][2])}"
    let = f"let {stmt['name']} = " if stmt.get("name") and do in ("insert", "call") else ""
    if do in ("let", "var"):
        type_ = f": {stmt['type']}" if "type" in stmt else ""
        return f"{do} {stmt['name']}{type_} = {stmt['value']}" + (f" else {stmt['else']}" if "else" in stmt else "")
    if do == "insert":
        return f"{let}insert {stmt['table']} {{ {_pairs(stmt['values'])} }}"
    if do == "call":
        return f"{let}call {stmt['op']}({_pairs(stmt['args'])})"
    if do == "for":
        cond = parse_expr(stmt["where"]) if "where" in stmt else None
        return "for " + _tail(stmt["name"], parse_expr(stmt["source"]), cond)
    return {
        "assign": "{name} = {value}",
        "set": "{row}.{field} = {value}",
        "require": "require {cond} else {else}",
        "if": "if {cond}",
        "while": "while {cond}",
        "match": "match {value}",
        "fail": "fail {code}",
        "break": "break",
        "hole": "?{name}",
        "emit": "emit {head}",
        "continue": "continue",
        "return": "return {value}" if "value" in stmt else "return",
        "perform": f"perform {stmt.get('effect')}({_pairs(stmt.get('args', {}))})",
    }[do].format_map({k: v for k, v in stmt.items() if isinstance(v, str)})


def print_statements(body: list[Stmt], indent: int = 1, ids: bool = False) -> list[str]:
    out: list[str] = []

    def line(text: str, stmt: Stmt | None = None, depth: int = 0) -> None:
        margin = f"{stmt['id'] if stmt else '':>4} | " if ids else ""
        out.append(margin + "  " * (indent + depth) + text)

    for stmt in body:
        if stmt.get("note"):
            line(f"# {stmt['note']}")
        if "text" in stmt:
            line(f"{print_statement(stmt)} {{", stmt)
            for part in shift(stmt["text"], "  ").splitlines():
                line(part)
            line("}")
            continue
        head, inner = print_statement(stmt), blocks(stmt)
        line(f"{head} {{" if inner or "cases" in stmt else head, stmt)
        if "cases" in stmt:
            for case in stmt["cases"]:
                binds = f"({', '.join(case['binds'])})" if case.get("binds") else ""
                line(f"{case['case']}{binds} {{" + ("" if case["body"] else " }"), depth=1)
                if case["body"]:
                    out += print_statements(case["body"], indent + 2, ids)
                    line("}", depth=1)
        else:
            for name, block in inner.items():
                if name != "else" or block:
                    if name == "else":
                        line("} else {")
                    out += print_statements(block, indent + 1, ids)
        if inner or "cases" in stmt:
            line("}")
    return out


def signature(kind: str, name: str, decl: dict[str, Any]) -> str:
    """A declaration on one line, without its body."""
    if kind == "enums":
        variants = [f"{v}({_pairs(f)})" if f else v for v, f in decl["variants"].items()]
        return f"enum {name} {{ {', '.join(variants)} }}"
    if kind == "records":
        return f"record {name} {{ {_pairs(decl['fields'])} }}"
    if kind == "tables":
        return f"table {name} {{ {_pairs({f: spec['type'] for f, spec in decl['fields'].items()})} }}"
    if kind == "invariants":
        return f"invariant {name}: {decl['expr']}"
    if kind == "laws":
        where = f" where {decl['where']}" if "where" in decl else ""
        return f"law {name}({_pairs(decl['params'])}){where}: {decl['expr']}"
    if kind == "effects":
        return f"effect {name}({_pairs(decl['params'])}) -> {' | '.join(decl['outcomes'])}"
    word = "fn" if kind == "functions" else "internal operation" if decl.get("internal") else "operation"
    returns = f" -> {decl['returns']}" if "returns" in decl else ""
    can = f" can {', '.join(decl['can'])}" if decl.get("can") else ""
    return f"{word} {name}({_pairs(decl['params'])}){returns}{can}"


def print_declaration(kind: str, name: str, decl: dict[str, Any], ids: bool = False) -> str:
    lines = [f"# {decl['doc']}"] if decl.get("doc") else []
    if kind == "tables":
        lines.append(f"table {name} {{")
        for field, spec in decl["fields"].items():
            default = f" = {spec['default']}" if "default" in spec else ""
            lines.append(f"  {field}: {spec['type']}{default}")
        for field, pairs in decl.get("flows", {}).items():
            by_old: dict[str, list[str]] = {}
            for old, new in pairs:
                by_old.setdefault(old, []).append(new)
            steps = [f"{old} -> {' | '.join(new)}" for old, new in by_old.items()]
            lines.append(f"  flow {field}: {', '.join(steps)}")
        lines.append("}")
    elif "body" in decl:
        ensures = [f"\n  ensures {e}" for e in decl.get("ensures", [])]
        lines.append(signature(kind, name, decl) + "".join(ensures) + ("\n{" if ensures else " {"))
        lines += [*print_statements(decl["body"], ids=ids), "}"]
    else:
        lines.append(signature(kind, name, decl))
    return "\n".join(lines)


def print_program(program: Program, ids: bool = False) -> str:
    parts = [print_declaration(k, name, decl, ids) for k in KINDS for name, decl in program[k].items()]
    return "\n\n".join(parts) + "\n"

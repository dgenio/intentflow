"""A calculator for whole-number sums, on a small in-memory database."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}


def _tokenize(source):
    tokens = []
    i = 0
    while i < len(source):
        ch = source[i]
        if ch.isspace():
            i += 1
        elif ch.isdigit() and ch.isascii():
            j = i
            while j < len(source) and source[j].isdigit() and source[j].isascii():
                j += 1
            tokens.append(("num", int(source[i:j])))
            i = j
        elif ch in "+-*/()":
            tokens.append((ch, ch))
            i += 1
        else:
            raise Fail("bad_input")
    return tokens


class _Parser:
    # expr   := term (('+' | '-') term)*
    # term   := unary (('*' | '/') unary)*
    # unary  := '-' unary | primary
    # primary := number | '(' expr ')'
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos][0] if self.pos < len(self.tokens) else None

    def take(self):
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse(self):
        if not self.tokens:
            raise Fail("bad_input")
        tree = self.expr()
        if self.pos != len(self.tokens):
            raise Fail("bad_input")
        return tree

    def expr(self):
        tree = self.term()
        while self.peek() in ("+", "-"):
            op = self.take()[0]
            tree = (op, tree, self.term())
        return tree

    def term(self):
        tree = self.unary()
        while self.peek() in ("*", "/"):
            op = self.take()[0]
            tree = (op, tree, self.unary())
        return tree

    def unary(self):
        negations = 0
        while self.peek() == "-":
            self.take()
            negations += 1
        tree = self.primary()
        if negations % 2:
            tree = ("neg", tree)
        return tree

    def primary(self):
        kind = self.peek()
        if kind == "num":
            return ("num", self.take()[1])
        if kind == "(":
            self.take()
            tree = self.expr()
            if self.peek() != ")":
                raise Fail("bad_input")
            self.take()
            return tree
        raise Fail("bad_input")


def _evaluate(tree):
    kind = tree[0]
    if kind == "num":
        return tree[1]
    if kind == "neg":
        return -_evaluate(tree[1])
    left = _evaluate(tree[1])
    right = _evaluate(tree[2])
    if kind == "+":
        return left + right
    if kind == "-":
        return left - right
    if kind == "*":
        return left * right
    if right == 0:
        raise Fail("division_by_zero")
    return left // right


def calculate(db, source: "text") -> int:
    tree = _Parser(_tokenize(source)).parse()
    return _evaluate(tree)


FUNCTIONS = [calculate]
OPERATIONS = []

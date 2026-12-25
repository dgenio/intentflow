"""The source form: a small subset of Python, so that Python itself can check every compiler.

Allowed: integers, m[e], the binary operators of core.py, comparisons, `a if c else b` (both sides are evaluated),
`while`, `if`, `for v in range(a, b)`, assignment, and one `return` at the end. `and` and `or` may only stand at the
top of a condition; they become branches.
"""
import ast

from .core import Program

OPS = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.FloorDiv: "div", ast.Mod: "rem", ast.BitAnd: "and",
       ast.BitOr: "or", ast.BitXor: "xor", ast.LShift: "shl", ast.RShift: "shr"}


def parse(source):
    """(name, parameters, block). Expressions: ("num", v), ("var", x), ("load", a), (op, a, b[, c]).
    Statements: ("set", x, e), ("store", a, v), ("if", c, then, else), ("loop", head, c, body), ("ret", e)."""
    fn = ast.parse(source).body[0]
    fresh = iter(range(1000))

    def expr(e):
        if isinstance(e, ast.Constant):
            return ("num", int(e.value))
        if isinstance(e, ast.Name):
            return ("var", e.id)
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub):
            return ("num", -e.operand.value) if isinstance(e.operand, ast.Constant) else ("sub", ("num", 0), expr(e.operand))
        if isinstance(e, ast.BinOp):
            return (OPS[type(e.op)], expr(e.left), expr(e.right))
        if isinstance(e, ast.Subscript):
            return ("load", expr(e.slice))
        if isinstance(e, ast.IfExp):
            return ("sel", expr(e.test), expr(e.body), expr(e.orelse))
        if isinstance(e, ast.Compare):
            a, b, op = expr(e.left), expr(e.comparators[0]), type(e.ops[0])
            swap, invert = op in (ast.Gt, ast.LtE), op in (ast.LtE, ast.GtE, ast.NotEq)
            test = ("eq" if op in (ast.Eq, ast.NotEq) else "lt", *((b, a) if swap else (a, b)))
            return ("eq", test, ("num", 0)) if invert else test
        raise SyntaxError(ast.dump(e))

    def condition(e, out):
        if not isinstance(e, ast.BoolOp):
            return expr(e)
        t = f"_{next(fresh)}"
        out.append(("set", t, condition(e.values[0], out)))
        for v in e.values[1:]:
            inner = []
            inner.append(("set", t, condition(v, inner)))
            out.append(("if", ("var", t), *((inner, []) if isinstance(e.op, ast.And) else ([], inner))))
        return ("var", t)

    def block(body):
        out = []
        for s in body:
            if isinstance(s, ast.AugAssign):
                s = ast.Assign([s.target], ast.BinOp(s.target, s.op, s.value))
            if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name):
                out.append(("set", s.targets[0].id, expr(s.value)))
            elif isinstance(s, ast.Assign):
                out.append(("store", expr(s.targets[0].slice), expr(s.value)))
            elif isinstance(s, ast.If):
                c = condition(s.test, out)
                out.append(("if", c, block(s.body), block(s.orelse)))
            elif isinstance(s, ast.While):
                head = []
                c = condition(s.test, head)
                out.append(("loop", head, c, block(s.body)))
            elif isinstance(s, ast.For):
                v, (a, b) = s.target.id, map(expr, s.iter.args)
                step = ("set", v, ("add", ("var", v), ("num", 1)))
                out += [("set", v, a), ("loop", [], ("lt", ("var", v), b), block(s.body) + [step])]
            elif isinstance(s, ast.Return):
                out.append(("ret", expr(s.value)))
            else:
                raise SyntaxError(ast.dump(s))
        return out

    return fn.name, [a.arg for a in fn.args.args], block(fn.body)


def slots_of(params, block):
    """Parameters first, then variables in the order in which they are first assigned."""
    slots = {x: i for i, x in enumerate(params)}

    def visit(block):
        for s in block:
            if s[0] == "set":
                slots.setdefault(s[1], len(slots))
            for part in s[1:]:
                if isinstance(part, list):
                    visit(part)
    visit(block)
    return slots


def compile_stack(params, block):
    slots, code = slots_of(params, block), []

    def expr(e):
        if e[0] == "num":
            code.append(("const", (e[1],)))
        elif e[0] == "var":
            code.append(("get", slots[e[1]]))
        else:
            for a in e[1:]:
                expr(a)
            code.append((e[0],))

    def walk(block):
        for s in block:
            if s[0] == "set":
                expr(s[2])
                code.append(("set", slots[s[1]]))
            elif s[0] == "store":
                expr(s[1])
                expr(s[2])
                code.append(("store",))
            elif s[0] == "ret":
                expr(s[1])
                code.append(("ret",))
            elif s[0] == "if":
                expr(s[1])
                code.append(("if",))
                walk(s[2])
                if s[3]:
                    code.append(("else",))
                    walk(s[3])
                code.append(("end",))
            else:
                code.append(("loop",))
                walk(s[1])
                expr(s[2])
                code.append(("while",))
                walk(s[3])
                code.append(("end",))
    walk(block)
    return Program("stack", len(slots), tuple(code))

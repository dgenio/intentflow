"""Programs as genotypes: random programs, single mutations, and a plain search without crossover.

A mutation is, with equal chance, a substitution, an insertion or a deletion.
substitution  one gene gets another legal value. Genes are opcodes and operands; an opcode is replaced by one that
              takes the same kinds of operand.
insertion     one random operation that is not control. Sequences: at a random place. Graphs and trees: on a random
              arc or edge; the operation takes the old value as one of its inputs.
deletion      one instruction. Graphs and trees: its first input (a random one in trees) takes its place.
"""
from .codec import signature
from .core import ARITY, HALF, MASK, PURE, Program

LEAVES = ("num", "var")
STRAIGHT = {"stack": ("const", "get", "set", *PURE), "register": ("mov", *PURE), "flow": tuple(PURE), "tree": tuple(PURE)}
WITH_MEMORY = {k: (*v, "load", "store") for k, v in STRAIGHT.items()}


def immediate(r):
    return r.choice((0, 1, 2, -1)) if r.random() < .5 else r.randint(-16, 16)


def operand(r, kind, nslots):
    if kind == "i" or kind == "s" and r.random() < .3:
        return (immediate(r),)
    return r.randrange(nslots)


class Space:
    """What programs may be made of. `insert` lists the operations open to insertion and `swap` those open to
    substitution. The first `first` and the last `last` instructions keep their opcode and are never deleted."""

    def __init__(self, kind, insert, swap=None, table=None, first=0, last=0, longest=None):
        self.kind, self.table, self.first, self.last, self.longest = kind, table, first, last, longest
        self.signature = signature(kind, table)
        compounds = [f"#{i}" for i in range(len(table.bodies) if table else 0)]
        self.ops = [*insert, *compounds]
        self.alike = {}
        for op in [*swap, *compounds] if swap else self.signature:
            self.alike.setdefault(self.signature[op], []).append(op)

    def instruction(self, r, nslots):
        """On the stack half of the new instructions push a value: with fewer, almost every random program runs dry."""
        op = r.choice(("const", "get") if self.kind == "stack" and r.random() < .5 else self.ops)
        return (op, *(operand(r, k, nslots) for k in self.signature[op]))

    def protected(self, i, n):
        return i < self.first or i >= n - self.last

    def mutate(self, r, program):
        """A program with one change. Tries again if the change is not possible."""
        while True:
            code, nslots = list(program.code), program.nslots
            how = r.randrange(3)
            if (self.substitute, self.insert, self.delete)[how](r, code, nslots) and len(code) <= (self.longest or 1 << 30):
                n = len(code) if self.kind == "flow" else nslots
                return Program(self.kind, n, tuple(code), program.table)

    def substitute(self, r, code, nslots):
        at = r.randrange(sum(map(len, code)))
        for i, ins in enumerate(code):
            if at < len(ins):
                break
            at -= len(ins)
        kinds = self.signature[ins[0]]
        if at == 0:
            options = [op for op in self.alike.get(kinds, ()) if op != ins[0]]
            if not options or self.protected(i, len(code)):
                return False
            new = r.choice(options)
        else:
            new = operand(r, kinds[at - 1], nslots)
            if new == ins[at] or ins[0] == "arg" and self.first:
                return False
        code[i] = (*ins[:at], new, *ins[at + 1:])
        return True

    def insert(self, r, code, nslots):
        ins = self.instruction(r, nslots)
        if self.kind != "flow":
            code.insert(r.randint(0, len(code) - self.last), ins)
            return True
        i = r.randrange(len(code))
        ports = [p for p, k in enumerate(self.signature[code[i][0]], 1) if k == "s"]
        if not ports:
            return False
        p, q = r.choice(ports), r.randrange(1, len(ins))
        code.append((*ins[:q], code[i][p], *ins[q + 1:]))
        code[i] = (*code[i][:p], len(code) - 1, *code[i][p + 1:])
        return True

    def delete(self, r, code, nslots):
        i = r.randrange(len(code))
        if self.protected(i, len(code)) or code[i][0] == "arg" or len(code) == 1:
            return False
        if self.kind != "flow":
            del code[i]
            return True
        op, *xs = code[i]
        data = xs[1] if op in ("steer_t", "steer_f", "carry", "merge", "inv") else xs[0]
        last = len(code) - 1

        def moved(x):       # users of node i now use its input; the last node takes its place
            x = data if x == i else x
            return (0,) if x == i else i if x == last else x
        code[i] = code[last]
        code.pop()
        code[:] = [(o, *map(moved, ys)) for o, *ys in code]
        return True


# --- trees: expressions and statement lists of ir.py

class TreeSpace:
    """Compounds are expressions with holes. A tree that uses one is written out in full before it runs."""

    def __init__(self, names, table=None, longest=None, memory=True):
        self.names, self.table, self.longest = names, table, longest
        self.arity = {**ARITY, **({"load": 1} if memory else {})}
        self.arity.update((f"#{i}", len(k)) for i, k in enumerate(table.kinds if table else ()))
        self.ops = list(self.arity)

    def leaf(self, r):
        return ("num", immediate(r)) if r.random() < .3 else ("var", r.choice(self.names))

    def random(self, r, size):
        """An expression with about `size` operations."""
        if size <= 0:
            return self.leaf(r)
        op = r.choice(self.ops)
        n = self.arity[op]
        share = [0] * n
        for _ in range(size - 1):
            share[r.randrange(n)] += 1
        return (op, *(self.random(r, s) for s in share))

    def mutate(self, r, tree):
        while True:
            spots = list(places(tree))
            if not spots:       # every statement was deleted
                return [("set", r.choice(self.names), self.random(r, 1))]
            how = r.randrange(3)
            path, node = r.choice(spots if how != 2 else [p for p in spots if p[1][0] not in LEAVES] or spots)
            new = (self.substitute, self.insert, self.delete)[how](r, node)
            if new is None or new == node:
                continue
            out = replace(tree, path, new)
            if not self.longest or sum(1 for _ in places(out)) <= self.longest:
                return out

    def substitute(self, r, node):
        op = node[0]
        if op == "set":
            return ("set", r.choice(self.names), node[2])
        if op in LEAVES:
            return self.leaf(r)
        if op in self.arity:
            options = [o for o in self.arity if self.arity[o] == self.arity[op] and o != op]
            return (r.choice(options), *node[1:]) if options else None
        return None

    def insert(self, r, node):
        if node[0] in LEAVES or node[0] in self.arity:
            op = r.choice(self.ops)
            args = [self.leaf(r) for _ in range(self.arity[op])]
            args[r.randrange(len(args))] = node
            return (op, *args)
        return [("set", r.choice(self.names), self.random(r, 1)), node]

    def delete(self, r, node):
        return r.choice(node[1:]) if node[0] in self.arity else [] if node[0] not in LEAVES else None

    def write_out(self, tree):
        if isinstance(tree, list):
            return [self.write_out(s) for s in tree]
        if tree[0] in LEAVES:
            return tree
        parts = [self.write_out(x) if isinstance(x, (tuple, list)) else x for x in tree[1:]]
        if tree[0][0] != "#":
            return (tree[0], *parts)
        done = []
        for op, *xs in self.table.body(tree[0]):
            done.append((op, *(parts[int(x[1:])] if isinstance(x, str) else ("num", x[0]) if len(x) == 1 else done[x[1]]
                               for x in xs)))
        return done[-1]


def places(tree, path=()):
    """Every expression and statement with its path."""
    if isinstance(tree, list):
        for i, s in enumerate(tree):
            yield from places(s, (*path, i))
        return
    yield path, tree
    if tree[0] not in LEAVES:
        for i, x in enumerate(tree[1:], 1):
            if isinstance(x, (tuple, list)):
                yield from places(x, (*path, i))


def replace(tree, path, new):
    """In a statement list, `new` may be a list of statements."""
    if not path:
        return new
    i, rest = path[0], path[1:]
    if isinstance(tree, list) and not rest and isinstance(new, list):
        return tree[:i] + new + tree[i + 1:]
    return tree[:i] + type(tree)([replace(tree[i], rest, new)]) + tree[i + 1:]


# --- straight-line programs on many inputs at once

def _wrapped(formula):
    return eval(f"lambda a, b: [(({formula}) + {HALF} & {MASK}) - {HALF} for x, y in zip(a, b)]")


def _plain(formula):
    return eval(f"lambda a, b: [{formula} for x, y in zip(a, b)]")


VECTOR = {"add": _wrapped("x + y"), "sub": _wrapped("x - y"), "mul": _wrapped("x * y"), "div": _wrapped("x // y"),
          "rem": _plain("x % y"), "and": _plain("x & y"), "or": _plain("x | y"), "xor": _plain("x ^ y"),
          "shl": _wrapped("x << (y & 63)"), "shr": _plain("x >> (y & 63)"), "lt": _plain("int(x < y)"),
          "eq": _plain("int(x == y)"), "sel": lambda c, a, b: [x if t else y for t, x, y in zip(c, a, b)]}


def _guarded(op):
    """Total semantics: dividing by zero gives 0."""
    plain = VECTOR[op]
    return lambda a, b: [v if y else 0 for v, y in zip(plain(a, [y or 1 for y in b]), b)]


STRICT, TOTAL = VECTOR, {**VECTOR, "div": _guarded("div"), "rem": _guarded("rem")}


def evaluate(kind, code, columns, nslots, total=False):
    """Outputs for all inputs, and the number of operations that ran. `columns` holds the inputs.

    Strict, as the machines are: no output if any input traps. Total: every program has an output. An operation that
    finds too few values on the stack is skipped, dividing by zero gives 0, and a missing result is 0."""
    n, table = len(columns[0]), TOTAL if total else STRICT
    value = lambda s, slots: [s[0]] * n if isinstance(s, tuple) else slots[s]
    slots, work = columns + [[0] * n] * (nslots - len(columns)), 0
    try:
        if kind == "flow":
            return _evaluate_graph(code, columns, value, table, total)
        if kind == "register":
            for op, *xs in code[:-1]:
                slots[xs[0]] = value(xs[1], slots) if op == "mov" else table[op](*(value(x, slots) for x in xs[1:]))
            return value(code[-1][1], slots), len(code)
        stack = []
        for op, *xs in code[:-1]:
            needs = 0 if op in ("const", "get") else 1 if op == "set" else ARITY[op]
            if needs > len(stack):
                if total:
                    continue
                return None, work
            work += 1
            if op == "const":
                stack.append([xs[0][0]] * n)
            elif op == "get":
                stack.append(slots[xs[0]])
            elif op == "set":
                slots[xs[0]] = stack.pop()
            else:
                stack[-needs:] = [table[op](*stack[-needs:])]
        return stack[-1] if stack else [0] * n if total else None, work + 1
    except ZeroDivisionError:
        return None, work


def _evaluate_graph(code, columns, value, table, total):
    done, waits, users, ready, fired = {}, {}, {}, [], 0
    for i, (_, *xs) in enumerate(code):
        need = {x for x in xs if not isinstance(x, tuple)}
        waits[i] = len(need)
        for x in need:
            users.setdefault(x, []).append(i)
        if not need:
            ready.append(i)
    out = [0] * len(columns[0]) if total else None
    while ready:
        i = ready.pop()
        op, *xs = code[i]
        fired += 1
        if op == "out":
            out = value(xs[0], done)
            continue
        done[i] = columns[xs[0][0]] if op == "arg" else table[op](*(value(x, done) for x in xs))
        for j in users.get(i, ()):
            waits[j] -= 1
            if not waits[j]:
                ready.append(j)
    return out, fired


def evaluate_tree(tree, columns, names, total=False):
    n, work, table = len(columns[0]), 0, TOTAL if total else STRICT

    def walk(e):
        nonlocal work
        work += 1
        if e[0] == "num":
            return [e[1]] * n
        if e[0] == "var":
            return columns[names.index(e[1])]
        return table[e[0]](*map(walk, e[1:]))
    try:
        return walk(tree), work
    except ZeroDivisionError:
        return None, work


class Straight:
    """Straight-line functions in one representation, as genotypes for `search`."""

    def __init__(self, kind, nargs, table=None, longest=32, extra=4):
        self.kind, self.nargs, self.table = kind, nargs, table
        self.names = [f"x{i}" for i in range(nargs)]
        self.nslots = nargs + extra
        if kind == "tree":
            self.space = TreeSpace(self.names, table, longest, memory=False)
        else:       # arguments and out come first in a graph; ret comes last in a sequence
            first, last = (nargs + 1, 0) if kind == "flow" else (0, 1)
            self.space = Space(kind, STRAIGHT[kind], STRAIGHT[kind], table, first, last, longest + first + last)

    def random(self, r, size):
        if self.kind == "tree":
            return self.space.random(r, size)
        n = self.nargs + 1 + size if self.kind == "flow" else self.nslots
        body = [self.space.instruction(r, n) for _ in range(size)]
        if self.kind == "flow":
            code = [("arg", (i,)) for i in range(self.nargs)] + [("out", operand(r, "s", n))] + body
        else:
            code = body + [("ret",) if self.kind == "stack" else ("ret", operand(r, "s", n))]
        return Program(self.kind, n, tuple(code), self.table)

    def mutate(self, r, x):
        return self.space.mutate(r, x)

    def evaluate(self, x, columns, total=False):
        if self.kind == "tree":
            return evaluate_tree(self.space.write_out(x) if self.table else x, columns, self.names, total)
        return evaluate(self.kind, x.flat()[0] if self.table else x.code, list(columns), x.nslots, total)

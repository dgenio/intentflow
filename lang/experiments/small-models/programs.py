"""Random programs over 4-bit values, and eight ways to write the same program down.

A program is a tuple of nodes in evaluation order. A node is (operation, source, ...). A source is a name: "a" and "b" are the
inputs, "1" "2" "3" "8" are constants, and an integer is the result of an earlier node. The last node is the result. Every operation is
total, so every program has a table of 256 results, and two programs mean the same if and only if their tables are equal.
"""

import random
from collections import Counter

import numpy as np

A, B = (np.repeat(np.arange(16), 16), np.tile(np.arange(16), 16))
LEAVES = {"a": A, "b": B, **{c: np.full(256, int(c)) for c in "1238"}}
OPS = {
    "add": lambda x, y: x + y & 15, "sub": lambda x, y: x - y & 15, "mul": lambda x, y: x * y & 15, "and": lambda x, y: x & y,
    "or": lambda x, y: x | y, "xor": lambda x, y: x ^ y, "shl": lambda x, y: x << (y & 3) & 15, "shr": lambda x, y: x >> (y & 3),
    "lt": lambda x, y: (x < y) * 1, "eq": lambda x, y: (x == y) * 1, "sel": lambda c, x, y: np.where(c != 0, x, y),
}  # fmt: skip
ARITY = {op: 3 if op == "sel" else 2 for op in OPS}
MOST, REGISTERS, LONGEST = 6, 4, 24  # nodes; registers; tokens of the longest tree


def tables(program):
    out = []
    for op, *sources in program:
        out.append(OPS[op](*(LEAVES[s] if isinstance(s, str) else out[s] for s in sources)))
    return out


def meaning(program) -> bytes:
    return tables(program)[-1].astype(np.uint8).tobytes()


def ordered(nodes, root):
    """The nodes that `root` needs, in the order in which a stack machine evaluates them."""
    place, out = {}, []

    def visit(n):
        if n not in place:
            op, *sources = nodes[n]
            sources = [s if isinstance(s, str) else visit(s) for s in sources]
            place[n] = len(out)
            out.append((op, *sources))
        return place[n]

    visit(root)
    return tuple(out)


# -- where programs come from ---------------------------------------------------

#: fragments that a world with habits uses again and again; "?" is an argument
HABITS = [
    ("sel", ("lt", "?0", "?1"), "?0", "?1"), ("sel", ("lt", "?0", "?1"), "?1", "?0"), ("shr", ("add", "?0", "?1"), "1"),
    ("sel", ("lt", "?0", "?1"), ("sub", "?1", "?0"), ("sub", "?0", "?1")), ("and", ("shr", "?0", "?1"), "1"),
    ("xor", "?0", ("shr", "?0", "1")), ("add", ("mul", "?0", "3"), "?1"), ("sel", ("eq", "?0", "?1"), "8", "?0"),
]  # fmt: skip


def draw(rng: random.Random, habits: bool):
    """One program of one to MOST nodes in which every node is used, and that is neither constant nor equal to a part of it."""
    while True:
        nodes, unused = [], []
        wanted = rng.randint(1, MOST)

        def source():
            r = rng.random()
            if unused and r < 0.6:
                return unused.pop(rng.randrange(len(unused)))
            if nodes and r < 0.7:
                return rng.randrange(len(nodes))
            return rng.choice("aabb1238") if r < 0.85 else rng.choice("ab")

        def place(tree, given):
            if isinstance(tree, str):
                return given.setdefault(tree, source()) if tree in ("?0", "?1") and tree not in given else given.get(tree, tree)
            sources = [place(t, given) for t in tree[1:]]
            nodes.append((tree[0], *sources))
            return len(nodes) - 1

        while len(nodes) < wanted:
            if habits and rng.random() < 0.6:
                unused.append(place(rng.choice(HABITS), {}))
            else:
                op = rng.choice(list(OPS))
                nodes.append((op, *(source() for _ in range(ARITY[op]))))
                unused.append(len(nodes) - 1)
        if len(unused) != 1 or len(nodes) > MOST:
            continue
        program = ordered(nodes, unused[0])
        *parts, last = tables(program)
        if (last == last[0]).all() or any((last == p).all() for p in (*parts, *LEAVES.values())):
            continue
        if len(tree(program)) <= LONGEST and register(program):
            return program


# -- notations: lists of tokens, and back ----------------------------------------

def tree(program, at=None):
    """Operations before their arguments. What is used twice is written twice."""
    op, *sources = program[-1 if at is None else at]
    return [op, *(t for s in sources for t in ([s] if isinstance(s, str) else tree(program, s)))]


def read_tree(tokens):
    nodes, i = [], 0

    def expr():
        nonlocal i
        t, i = tokens[i], i + 1
        if t in LEAVES:
            return t
        sources = [expr() for _ in range(ARITY[t])]
        nodes.append((t, *sources))
        return len(nodes) - 1

    expr()
    return nodes if i == len(tokens) else None


def stack(program):
    """Arguments before their operation. What is used twice is kept in a slot when it is made."""
    uses, slot, out = Counter(s for _, *ss in program for s in ss if isinstance(s, int)), {}, []

    def visit(n):
        if n in slot:
            return out.append(f"get{slot[n]}")
        op, *sources = program[n]
        for s in sources:
            out.append(s) if isinstance(s, str) else visit(s)
        out.append(op)
        if uses[n] > 1:
            slot[n] = len(slot)
            out.append(f"keep{slot[n]}")

    visit(len(program) - 1)
    return out


def read_stack(tokens):
    nodes, values, slots = [], [], {}
    for t in tokens:
        if t in LEAVES:
            values.append(t)
        elif t.startswith("keep"):
            slots[t[4:]] = values[-1]
        elif t.startswith("get"):
            values.append(slots[t[3:]])
        else:
            n = ARITY[t]
            if len(values) < n:
                return None
            nodes.append((t, *values[-n:]))
            values[-n:] = [len(nodes) - 1]
    return nodes if len(values) == 1 and values[0] == len(nodes) - 1 else None


def register(program):
    """Operation, target, sources. A register is used again as soon as its value is no longer needed."""
    last = {s: i for i, (_, *ss) in enumerate(program) for s in ss if isinstance(s, int)}
    free, home, out = [f"r{i}" for i in range(REGISTERS)], {}, []
    for i, (op, *sources) in enumerate(program):
        read = [s if isinstance(s, str) else home[s] for s in sources]
        for s in {s for s in sources if isinstance(s, int) and last[s] == i}:
            free.append(home.pop(s))
        if not free:
            return None
        free.sort()
        home[i] = free.pop(0)
        out += [op, home[i], *read]
    return out


def read_register(tokens):
    nodes, held, i = [], {}, 0
    while i < len(tokens):
        op, target = tokens[i], tokens[i + 1]
        sources = tokens[i + 2 : i + 2 + ARITY[op]]
        if len(sources) < ARITY[op] or not target.startswith("r"):
            return None
        nodes.append((op, *(s if s in LEAVES else held[s] for s in sources)))
        held[target], i = len(nodes) - 1, i + 2 + ARITY[op]
    return nodes


def flow(program):
    """Operation, sources. A source is the number of the instruction that made the value."""
    return [t for op, *ss in program for t in (op, *(s if isinstance(s, str) else f"n{s}" for s in ss))]


def near(program):
    """As flow, but a source says how many instructions back the value was made."""
    return [t for i, (op, *ss) in enumerate(program) for t in (op, *(s if isinstance(s, str) else f"-{i - s}" for s in ss))]


def _read_fields(tokens, number):
    nodes, i = [], 0
    while i < len(tokens):
        op = tokens[i]
        sources = tokens[i + 1 : i + 1 + ARITY[op]]
        if len(sources) < ARITY[op]:
            return None
        sources = [s if s in LEAVES else number(s, len(nodes)) for s in sources]
        if any(isinstance(s, int) and not 0 <= s < len(nodes) for s in sources):
            return None
        nodes.append((op, *sources))
        i += 1 + ARITY[op]
    return nodes


def read_flow(tokens):
    return _read_fields(tokens, lambda s, at: int(s[1:]) if s[0] == "n" else -1)


def read_near(tokens):
    return _read_fields(tokens, lambda s, at: at - int(s[1:]) if s[0] == "-" else -1)


OP_CODES, SOURCE_CODES = list(OPS), ["a", "b", "1", "2", "3", "8", *(f"n{i}" for i in range(MOST - 1))]


def bits(program):
    """flow in binary: four bits for the operation and for each source."""
    return [b for t in flow(program) for b in f"{(OP_CODES if t in OPS else SOURCE_CODES).index(t):04b}"]


def read_bits(tokens):
    out, i, need = [], 0, 0
    while i < len(tokens):
        four, i = "".join(tokens[i : i + 4]), i + 4
        table = SOURCE_CODES if need else OP_CODES
        if len(four) < 4 or int(four, 2) >= len(table):
            return None
        t = table[int(four, 2)]
        need = need - 1 if need else ARITY[t]
        out.append(t)
    return None if need else read_flow(out)


def whole(program):
    """flow with one token for each different instruction."""
    return [" ".join((op, *(s if isinstance(s, str) else f"n{s}" for s in ss))) for op, *ss in program]


def read_whole(tokens):
    return read_flow([t for w in tokens for t in w.split()])


NOTATIONS = {"tree": (tree, read_tree), "stack": (stack, read_stack), "register": (register, read_register), "flow": (flow, read_flow),
             "near": (near, read_near), "bits": (bits, read_bits), "whole": (whole, read_whole)}  # fmt: skip


def understood(read, tokens):
    """The table of what the tokens say, or None if they are not a program."""
    try:
        nodes = read(tokens)
        return meaning(nodes) if nodes else None
    except (KeyError, IndexError, RecursionError, ValueError):
        return None


# -- compounds: a tree with some fragments as single operations -------------------

def nested(program, at=None):
    op, *sources = program[-1 if at is None else at]
    return (op, *(s if isinstance(s, str) else nested(program, s) for s in sources))


def fragments(t, size=3):
    """Every connected piece of two to `size` operations at the root of `t`, arguments in order of first appearance."""

    def cuts(t, room):
        if isinstance(t, str):
            yield t, 0
            return
        if room:
            rows = [((t[0],), 1)]
            for child in t[1:]:
                rows = [((*done, piece), used + n) for done, used in rows for piece, n in [(("?", child), 0), *(cuts(child, room - used))] if used + n <= room]
            yield from rows

    for piece, n in cuts(t, size):
        if n >= 2:
            yield numbered(piece)[0]


def numbered(piece):
    """Equal arguments get the same number; also returns the arguments."""
    given = []

    def walk(p):
        if isinstance(p, str):
            return p
        if p[0] == "?":
            if p[1] not in given:
                given.append(p[1])
            return f"?{given.index(p[1])}"
        return (p[0], *map(walk, p[1:]))

    return walk(piece), given


def match(pattern, t, given):
    if isinstance(pattern, str):
        if pattern[0] == "?":
            return given.setdefault(pattern, t) == t
        return pattern == t
    return not isinstance(t, str) and pattern[0] == t[0] and len(pattern) == len(t) and all(match(p, c, given) for p, c in zip(pattern[1:], t[1:]))


def length(t):
    return 1 if isinstance(t, str) else 1 + sum(map(length, t[1:]))


def write(t, table):
    """Tokens of `t`, each node written with the entry that gives the shortest text."""
    if isinstance(t, str):
        return [t]
    best = [t[0], *(x for c in t[1:] for x in write(c, table))]
    for k, pattern in enumerate(table):
        given = {}
        if match(pattern, t, given):
            text = [f"#{k}", *(x for i in range(len(given)) for x in write(given[f"?{i}"], table))]
            best = min(best, text, key=len)
    return best


def expand(pattern, given):
    if isinstance(pattern, str):
        return given[int(pattern[1:])] if pattern[0] == "?" else pattern
    return (pattern[0], *(expand(p, given) for p in pattern[1:]))


def arguments(pattern):
    if isinstance(pattern, str):
        return {pattern} if pattern[0] == "?" else set()
    return set().union(*map(arguments, pattern[1:]))


def read_with(table):
    def read(tokens):
        i = 0

        def expr():
            nonlocal i
            t, i = tokens[i], i + 1
            if t in LEAVES:
                return t
            if t[0] == "#":
                pattern = table[int(t[1:])]
                return expand(pattern, [expr() for _ in arguments(pattern)])
            return (t, *(expr() for _ in range(ARITY[t])))

        t = expr()
        if i != len(tokens) or isinstance(t, str) or length(t) > 400:
            return None
        nodes = []

        def place(t):
            if isinstance(t, str):
                return t
            nodes.append((t[0], *map(place, t[1:])))
            return len(nodes) - 1

        place(t)
        return nodes

    return read


def found(programs, count=8):
    """Greedy: again and again the fragment that saves most tokens, given those chosen before."""
    trees, table = [nested(p) for p in programs], []
    options = Counter(f for t in trees for sub in subtrees(t) for f in set(fragments(sub)))
    candidates = [f for f, n in sorted(options.items(), key=lambda x: (-x[1] * (length(x[0]) - 1), str(x[0])))[:60]]
    now = sum(len(write(t, table)) for t in trees)
    while len(table) < count:
        best, f = min(((sum(len(write(t, [*table, f])) for t in trees), str(f)), f) for f in candidates if f not in table)
        table.append(f)
        assert best[0] <= now
        now = best[0]
    return table


def subtrees(t):
    if not isinstance(t, str):
        yield t
        for c in t[1:]:
            yield from subtrees(c)


def random_fragments(programs, rng, count=8):
    """Fragments of the same kind as the found ones, each from a random place of a random program."""
    table = []
    while len(table) < count:
        options = sorted({f for f in fragments(rng.choice(list(subtrees(nested(rng.choice(programs))))))}, key=str)
        if options and (f := rng.choice(options)) not in table:
            table.append(f)
    return table

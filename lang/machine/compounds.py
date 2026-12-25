"""Compound instructions: how they are written, versioned, found, and fitted to programs.

A compound is a list of base operations whose operands are fixed or holes ("h0", "h1", ...). In a flow compound,
("t", j) is the result of its j-th operation and the last operation gives the result. Running a compound is by
definition running that list, so a table changes size and speed and never results. The id of a table is a hash of its
content: a program names the exact table it was written with.
"""
import hashlib
from collections import Counter, defaultdict

from .codec import leb, zigzag
from .core import CONTROL, PURE, SIGNATURES, Program


def is_hole(x):
    return isinstance(x, str)


class Table:
    def __init__(self, kind, bodies):
        self.kind, self.bodies = kind, tuple(bodies)
        self.kinds = [self._kinds(b) for b in self.bodies]
        self.id = hashlib.sha256(self.data()).digest()[:4]

    def _kinds(self, body):
        """The kind of each hole: a slot if any of its uses needs a slot."""
        found = {}
        for op, *operands in body:
            for x, k in zip(operands, SIGNATURES[self.kind][op]):
                if is_hole(x):
                    found[int(x[1:])] = "x" if "x" in (k, found.get(int(x[1:]))) else k
        return "".join(found[i] for i in range(len(found)))

    def data(self):
        """The table as bytes, which is what it costs to send. Two low bits: hole, slot, immediate, inner result."""
        ops = list(SIGNATURES[self.kind])
        out = bytes([ops.index("add")]) + leb(len(self.bodies))
        for body in self.bodies:
            out += leb(len(body))
            for op, *operands in body:
                out += bytes([ops.index(op)])
                for x in operands:
                    v, tag = ((int(x[1:]), 0) if is_hole(x) else (x, 1) if isinstance(x, int) else
                              (zigzag(x[0]), 2) if len(x) == 1 else (x[1], 3))
                    out += leb(v << 2 | tag)
        return out

    def body(self, op):
        return self.bodies[int(op[1:])]

    def expand(self, program):
        """Inner nodes of a flow compound go to the end, so that references to other nodes stay right."""
        flat, lead, tail = [], [], []
        for op, *operands in program.code:
            if op[0] != "#":
                flat.append((op, *operands))
                lead.append(True)
                continue
            body = self.body(op)
            base = len(program.code) + len(tail)
            fill = lambda x: operands[int(x[1:])] if is_hole(x) else base + x[1] if isinstance(x, tuple) and len(x) == 2 else x
            real = [(o, *map(fill, xs)) for o, *xs in body]
            if program.kind == "flow":
                tail += real[:-1]
                flat.append(real[-1])
                lead.append(True)
            else:
                flat += real
                lead += [True] + [False] * (len(real) - 1)
        return flat + tail, lead + [False] * len(tail)


def size(kinds, operands):
    """Bytes in byte form of one instruction."""
    return 1 + sum(len(leb((zigzag(x[0]) if isinstance(x, tuple) else x) << (k == "s"))) for k, x in zip(kinds, operands))


def _bind(pattern, x, bound):
    if is_hole(pattern):
        return bound.setdefault(pattern, x) == x
    return pattern == x


def _match_sequence(body, code, at):
    if at + len(body) > len(code):
        return None
    bound = {}
    for (op, *patterns), (real, *operands) in zip(body, code[at:at + len(body)]):
        if op != real or not all(_bind(p, x, bound) for p, x in zip(patterns, operands)):
            return None
    return [bound[f"h{i}"] for i in range(len(bound))]


def _match_graph(body, code, root, users):
    """Inner nodes must have no other user, or their value would be lost. Returns the operands and the nodes used up."""
    bound, inner, todo = {}, [], [(len(body) - 1, root)]
    while todo:
        j, i = todo.pop()
        op, *operands = code[i]
        if op != body[j][0]:
            return None
        for p, x in zip(body[j][1:], operands):
            if isinstance(p, tuple) and len(p) == 2:
                if isinstance(x, tuple) or users[x] != 1 or x == root:
                    return None
                inner.append(x)
                todo.append((p[1], x))
            elif not _bind(p, x, bound):
                return None
    return [bound[f"h{i}"] for i in range(len(bound))], inner


def cover(code, table):
    """The code as a list of (body, kinds, operands, positions). Sequences: the smallest. Graphs: largest match first."""
    kind = table.kind
    base = {op: ((op, *(f"h{i}" for i in range(len(k)))),) for op, k in SIGNATURES[kind].items()}
    entries = defaultdict(list)
    for body, kinds in zip(table.bodies, table.kinds):
        entries[body[-1][0] if kind == "flow" else body[0][0]].append((body, kinds))
    single = lambda i: (base[code[i][0]], SIGNATURES[kind][code[i][0]], list(code[i][1:]), [i])
    if kind == "flow":
        users = Counter(x for _, *xs in code for x in xs if isinstance(x, int))
        gone, out = set(), {}
        for i in sorted(range(len(code)), key=lambda i: (code[i][0] in PURE, -i)):
            if i in gone:
                continue
            out[i] = single(i)
            for body, kinds in sorted(entries[code[i][0]], key=lambda e: -len(e[0])):
                found = _match_graph(body, code, i, users)
                if found and not gone & set(found[1]) and not any(x in out for x in found[1]):
                    out[i] = (body, kinds, found[0], [i] + found[1])
                    gone |= set(found[1])
                    break
        return [out[i] for i in sorted(out)]
    best = [(0, None)] * (len(code) + 1)
    for i in reversed(range(len(code))):
        options = [single(i)]
        for body, kinds in entries[code[i][0]]:
            operands = _match_sequence(body, code, i)
            if operands is not None:
                options.append((body, kinds, operands, list(range(i, i + len(body)))))
        best[i] = min(((size(k, o) + best[i + len(at)][0], (b, k, o, at)) for b, k, o, at in options), key=lambda x: x[0])
    out, i = [], 0
    while i < len(code):
        out.append(best[i][1])
        i += len(best[i][1][3])
    return out


def compress(program, table):
    """The same program written with the compounds."""
    code = program.flat()[0]
    names = {body: f"#{i}" for i, body in enumerate(table.bodies)}
    parts = cover(code, table)
    new = {at[0]: n for n, (_, _, _, at) in enumerate(parts)}
    fix = (lambda x: new[x] if isinstance(x, int) else x) if program.kind == "flow" else lambda x: x
    out = tuple((names.get(body, body[0][0]), *map(fix, operands)) for body, _, operands, _ in parts)
    return Program(program.kind, len(out) if program.kind == "flow" else program.nslots, out, table)


def _joined(a, b, port=None):
    """Variants of "a, then b" as one compound: all operands free; equal slots tied; immediates fixed; both.
    Gives each body with the operands that this occurrence would still have to write."""
    (body_a, _, xs, _), (body_b, _, ys, _) = a, b
    if port is not None:
        ys = ys[:port] + ys[port + 1:]
    out = {}
    for tie in (False, True):
        for fix in (False, True):
            names, left, tied = [], [], {}
            for v in xs + ys:
                if fix and isinstance(v, tuple):
                    names.append(v)
                elif tie and v in tied:
                    names.append(tied[v])
                else:
                    names.append(f"h{len(left)}")
                    left.append(v)
                    if isinstance(v, int):
                        tied[v] = names[-1]
            na, nb = names[:len(xs)], names[len(xs):]
            if port is not None:
                nb.insert(port, ("t", len(body_a) - 1))
            out[_renumber(_fill(body_a, na, 0) + _fill(body_b, nb, len(body_a)))] = left
    return out


def _fill(body, values, shift):
    """Put values in the holes and move the references to inner results."""
    def one(p):
        if is_hole(p):
            return values[int(p[1:])]
        return ("t", p[1] + shift) if isinstance(p, tuple) and len(p) == 2 else p
    return tuple((op, *map(one, ps)) for op, *ps in body)


def _renumber(body):
    names = {}
    return tuple((op, *(names.setdefault(p, f"h{len(names)}") if is_hole(p) else p for p in ps)) for op, *ps in body)


def candidates(codes, table, weights, by):
    """Every way to join two neighbours, with what it would save. A control operation can only be last."""
    gain = Counter()
    for code, weight in zip(codes, weights):
        parts = cover(code, table)
        if table.kind == "flow":
            home = {at[0]: part for part in parts for at in [part[3]]}
            users = Counter(x for part in parts for x in part[2] if isinstance(x, int))
            whole = (*PURE, "load", "store", "steer_t", "steer_f", "out")     # these take all their inputs at once
            pairs = [(home[x], part, port) for part in parts if part[0][-1][0] in whole for port, x in enumerate(part[2])
                     if isinstance(x, int) and users[x] == 1 and home[x][0][-1][0] in PURE and home[x] is not part]
        else:
            pairs = [(a, b, None) for a, b in zip(parts, parts[1:]) if a[0][-1][0] not in CONTROL]
        for a, b, port in pairs:
            before = size(a[1], a[2]) + size(b[1], b[2])
            for body, left in _joined(a, b, port).items():
                gain[body] += before - size("s" * len(left), left) if by == "bytes" else weight[b[3][0]]
    return gain


def discover(programs, count, by="bytes", weights=None, choose=None, only=None):
    """Add the best join of two neighbours, rewrite the programs with it, and repeat. `choose` replaces "best"; `only`
    limits the operations that a compound may contain."""
    kind = programs[0].kind
    codes = [p.flat()[0] for p in programs]
    weights = weights or [[1] * len(c) for c in codes]
    table = Table(kind, ())
    while len(table.bodies) < count:
        gain = candidates(codes, table, weights, by)
        gain = Counter({b: g for b, g in gain.items() if b not in table.bodies and (not only or all(o[0] in only for o in b))})
        if not gain:
            break
        if by == "bytes":
            for body in gain:
                gain[body] -= len(Table(kind, [body]).data()) - 2
        body = choose(gain) if choose else max(gain, key=lambda b: (gain[b], repr(b)))
        if not choose and gain[body] <= 0:
            break
        table = Table(kind, table.bodies + (body,))
    return table


def random_table(programs, count, r, only=None):
    """The control: the same procedure, but each step takes any join that occurs, however rare."""
    return discover(programs, count, choose=lambda gain: r.choice(sorted(gain, key=repr)), only=only)

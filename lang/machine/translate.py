"""Translations between the machines. Each keeps the outcome of every run that ends `ok`.

stack -> register   follows the stack while reading the code, so most stack traffic becomes register names
register -> stack   one instruction at a time
register -> flow    registers become arcs; loops and branches become carry, inv, merge and steer nodes
flow -> register    only for graphs without cycles and without steering, by sorting the nodes
"""
from .core import ARITY, PURE, Invalid, Program, Trap


def imm(s):
    return isinstance(s, tuple)


def stack_to_register(program):
    """Needs code whose stack is empty at every branch and join, which is what `ir.compile_stack` writes."""
    first_temp = nslots = program.nslots
    out, stack = [], []

    def temp():
        nonlocal nslots
        t = next(t for t in range(first_temp, first_temp + len(stack) + 9) if t not in stack)
        nslots = max(nslots, t + 1)
        return t

    for op, *operands in program.flat()[0]:
        if len(stack) < (ARITY[op] if op in PURE else {"store": 2, "set": 1, "load": 1, "ret": 1}.get(op, 0)):
            raise Invalid("not enough values")
        if op in ("const", "get"):
            stack.append(operands[0])
        elif op == "set":
            slot, value = operands[0], stack.pop()
            if slot in stack:       # its old value is still needed
                t = temp()
                out.append(("mov", t, slot))
                stack = [t if s == slot else s for s in stack]
            if not imm(value) and value >= first_temp and out[-1][:2][1:] == (value,) and value not in stack:
                out[-1] = (out[-1][0], slot, *out[-1][2:])
            elif value != slot:
                out.append(("mov", slot, value))
        elif op in PURE or op == "load":
            n = ARITY.get(op, 1)
            stack, values = stack[:-n], stack[-n:]
            t = temp()
            out.append((op, t, *values))
            stack.append(t)
        elif op == "store":
            stack, values = stack[:-2], stack[-2:]
            out.append((op, *values))
        else:
            if op in ("if", "while") and not stack:
                raise Invalid("not enough values")
            out.append((op, stack.pop()) if op in ("if", "while", "ret") else (op,))
            if stack and op != "ret":
                raise Invalid("stack not empty at a branch")
    return Program("register", nslots, tuple(out))


def register_to_stack(program):
    out = []
    for op, *operands in program.flat()[0]:
        writes = op == "mov" or op == "load" or op in PURE
        out += [("const", s) if imm(s) else ("get", s) for s in operands[writes:]]
        if op != "mov":
            out.append((op,))
        if writes:
            out.append(("set", operands[0]))
    return Program("stack", program.nslots, tuple(out))


def parse_blocks(code):
    """Nested lists instead of markers: ("if", s, then, else) and ("loop", head, s, body)."""
    code = iter(code)

    def block():
        out = []
        for ins in code:
            if ins[0] == "if":
                then, stop = block()
                other = block()[0] if stop[0] == "else" else []
                out.append(("if", ins[1], then, other))
            elif ins[0] == "loop":
                head, stop = block()
                if stop[0] != "while":
                    raise Invalid("a loop needs one while, outside any branch")
                out.append(("loop", head, stop[1], block()[0]))
            elif ins[0] in ("else", "end", "while"):
                return out, ins
            else:
                out.append(ins)
        return out, ("end",)
    return block()[0]


def assigned(block):
    out = set()
    for op, *rest in block:
        if op == "if":
            out |= assigned(rest[1]) | assigned(rest[2])
        elif op == "loop":
            out |= assigned(rest[0]) | assigned(rest[2])
        elif op == "load":
            out |= {rest[0], "mem"}
        elif op == "store":
            out.add("mem")
        elif op != "ret":
            out.add(rest[0])
    return out


def register_to_flow(program, nargs):
    """A loop needs some arc to tell it that it was entered. Any will do, so take the one that costs the fewest nodes."""
    return min((_to_flow(program, nargs, k) for k in ["mem", *range(program.nslots)]), key=lambda p: len(p.code))


def _to_flow(program, nargs, prefer):
    """`env` maps every register to the arc or immediate that holds its value; "mem" is the order of memory accesses.

    Inside a region (the whole program, a branch, a loop body) every arc in env carries one value per visit of the
    region. All registers are carried through first; nodes that nothing needs are removed at the end.
    """
    nodes = []

    def node(op, *operands):
        if op in PURE and all(map(imm, operands)):
            try:
                return (PURE[op](*(v for v, in operands)),)
            except Trap as trap:
                raise Invalid(f"constant operation traps: {trap}")
        nodes.append([op, *operands])
        return len(nodes) - 1

    def steer(op, c, env):
        return {k: s if imm(s) else node(op, c, s) for k, s in env.items()}

    def walk(block, env):
        read = lambda s: s if imm(s) else env[s]
        for op, *rest in block:
            if op == "if":
                c = read(rest[0])
                if imm(c):
                    env = walk(rest[1] if c[0] else rest[2], env)
                    continue
                a, b = (walk(b, steer(t, c, env)) for t, b in (("steer_t", rest[1]), ("steer_f", rest[2])))
                for k in sorted(assigned(rest[1]) | assigned(rest[2]), key=str):
                    env[k] = a[k] if a[k] == b[k] else node("merge", c, a[k], b[k])
            elif op == "loop":
                head, s, body = rest
                changed = assigned(head) | assigned(body)
                once = env["mem"] if imm(env[prefer]) else env[prefer]
                before, inside = dict(env), {}
                for k, v in env.items():
                    if k in changed:
                        inside[k] = node("carry", None, node("arg_like", once, v) if imm(v) else v, None)
                    else:
                        inside[k] = v if imm(v) else node("inv", None, v)
                top = dict(inside)
                at_test = walk(head, dict(inside))
                c = at_test[s] if not imm(s) else s
                if imm(c):
                    if c[0]:
                        raise Invalid("a loop that never ends")
                    env = walk(head, env)
                    continue
                after = walk(body, steer("steer_t", c, at_test))
                for k, i in top.items():
                    if not imm(i):
                        nodes[i][1] = c
                        if k in changed:
                            nodes[i][3] = after[k]
                env = {**before, **steer("steer_f", c, {k: at_test[k] for k in sorted(changed, key=str)})}
            elif op == "ret":
                node("out", read(rest[0]))
            elif op == "store":
                env["mem"] = node("store", read(rest[0]), read(rest[1]), env["mem"])
            elif op == "load":
                env[rest[0]] = env["mem"] = node("load", read(rest[1]), env["mem"])
            else:
                env[rest[0]] = read(rest[1]) if op == "mov" else node(op, *map(read, rest[1:]))
        return env

    # mem starts with an arc of its own, so that no memory access can run before its region is entered
    start = {"mem": node("arg", (0,))}
    start.update((i, node("arg", (i,)) if i < nargs else (0,)) for i in range(program.nslots))
    walk(parse_blocks(program.flat()[0]), start)
    nodes = [["sel", o[0], o[1], o[1]] if op == "arg_like" else [op, *o] for op, *o in nodes]
    return prune(nodes)


def prune(nodes):
    """Keep what the result, memory or a possible trap depends on."""
    keep, todo = set(), [i for i, (op, *_) in enumerate(nodes) if op in ("out", "store", "load", "div", "rem")]
    while todo:
        i = todo.pop()
        if i not in keep:
            keep.add(i)
            todo += [s for s in nodes[i][1:] if not imm(s)]
    new = {i: n for n, i in enumerate(sorted(keep))}
    code = tuple((nodes[i][0], *(s if imm(s) else new[s] for s in nodes[i][1:])) for i in sorted(keep))
    return Program("flow", len(code), code)


def flow_to_register(program):
    code, place, out = program.flat()[0], {}, []

    def visit(i, above):
        if i in place:
            return
        op, *operands = code[i]
        if i in above or op not in PURE and op not in ("arg", "out"):
            raise Invalid("only graphs of pure nodes without cycles")
        for s in operands:
            if not imm(s):
                visit(s, above | {i})
                if s not in place:
                    raise Invalid("waits for a node that sends nothing")
        read = [s if imm(s) else place[s] for s in operands]
        if op == "arg":
            place[i] = operands[0][0]
        elif op == "out":
            out.append(("ret", read[0]))
        else:
            place[i] = nargs + len(place)
            out.append((op, place[i], *read))

    nargs = max([n[1][0] + 1 for n in code if n[0] == "arg"], default=0)
    for i in sorted(range(len(code)), key=lambda i: code[i][0] == "out"):
        visit(i, frozenset())
    return Program("register", nargs + len(code), tuple(out))

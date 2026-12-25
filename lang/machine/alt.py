"""A second implementation that shares no code with core.py or codec.py. It is also the faster one.

It reads the bytes itself. An instruction becomes a Python function made from source text; a compound becomes one
function, so it costs one dispatch and its inner values never touch the stack. Dataflow is driven by arrivals (last
ready node first) and not by rounds. Tests compare it with core.py on random programs.
"""
from collections import deque
from functools import lru_cache

BINARY = "add sub mul div rem and or xor shl shr lt eq".split()
NAMES = {0: "const get set".split() + BINARY + "sel load store if else loop while end ret".split(),
         1: ["mov"] + BINARY + "sel load store if else loop while end ret".split(),
         2: ["arg"] + BINARY + "sel load store steer_t steer_f carry inv merge out".split()}
SHAPE = {0: {"const": "i", "get": "x", "set": "x"},
         1: {"mov": "xs", **{b: "xss" for b in BINARY}, "sel": "xsss", "load": "xs", "store": "ss", "if": "s",
             "while": "s", "ret": "s"},
         2: {"arg": "i", **{b: "ss" for b in BINARY}, "sel": "sss", "load": "ss", "store": "sss", "steer_t": "ss",
             "steer_f": "ss", "carry": "sss", "inv": "ss", "merge": "sss", "out": "s"}}
FORMULA = {"add": "W({}+{})", "sub": "W({}-{})", "mul": "W({}*{})", "div": "W({}//{})", "rem": "{}%{}",
           "and": "{}&{}", "or": "{}|{}", "xor": "{}^{}", "shl": "W({}<<({}&63))", "shr": "{}>>({}&63)",
           "lt": "1 if {}<{} else 0", "eq": "1 if {}=={} else 0", "sel": "{1} if {0} else {2}"}
WRAP = "(({})+0x8000000000000000&0xffffffffffffffff)-0x8000000000000000"


class Refused(Exception):
    pass


class Stop(Exception):
    pass


class Done(Exception):
    pass


def _formula(op, values):
    text = FORMULA[op].format(*values)
    return WRAP.format(text[2:-1]) if text.startswith("W(") else text


def _address(a):
    return f" if not 0<={a}<len(m): raise Stop('address')"


@lru_cache(None)
def _sequential(body, tags):
    """The function for one instruction. `tags` says for each operand whether it is an immediate."""
    lines, virtual, n = ["def h(s,r,m,o,t):"], [], 0

    def pop():
        nonlocal n
        if virtual:
            return virtual.pop()
        n += 1
        lines.append(f" v{n}=s.pop()")
        return f"v{n}"

    def compute(op, values):
        nonlocal n
        if op in ("div", "rem"):
            lines.append(f" if {values[1]}==0: raise Stop('div0')")
        if op == "load":
            lines.append(_address(values[0]))
        n += 1
        lines.append(f" v{n}=" + (f"m[{values[0]}]" if op == "load" else _formula(op, values)))
        return f"v{n}"

    for machine, op, *operands in body:
        def read(x):
            if isinstance(x, str):
                return f"o[{x[1:]}]" if tags[int(x[1:])] else f"r[o[{x[1:]}]]"
            return str(x[0]) if isinstance(x, tuple) else f"r[{x}]"
        name = lambda x: f"r[o[{x[1:]}]]" if isinstance(x, str) else f"r[{x}]"
        if op in ("const", "get"):
            n += 1
            lines.append(f" v{n}={read(operands[0]) if op == 'const' else name(operands[0])}")
            virtual.append(f"v{n}")
        elif op == "set":
            lines.append(f" {name(operands[0])}={pop()}")
        elif op == "mov":
            lines.append(f" {name(operands[0])}={read(operands[1])}")
        elif op in FORMULA or op == "load":
            if machine == 0:
                values = [pop() for _ in range(1 if op == "load" else 3 if op == "sel" else 2)][::-1]
                virtual.append(compute(op, values))
            else:
                lines.append(f" {name(operands[0])}={compute(op, [read(x) for x in operands[1:]])}")
        elif op == "store":
            v, a = (pop(), pop()) if machine == 0 else map(read, operands[::-1])
            lines += [_address(a), f" m[{a}]={v}"]
        else:
            test = None
            if op in ("if", "while", "ret"):
                test = pop() if machine == 0 else read(operands[0])
            lines += [f" s.append({v})" for v in virtual]
            virtual.clear()
            lines.append({"ret": f" raise Done({test})", "loop": " pass", "else": " return t", "end": " return t"}.get(
                op, f" if {test}==0: return t"))
    lines += [f" s.append({v})" for v in virtual]
    space = {"Stop": Stop, "Done": Done}
    exec("\n".join(lines + [" return None"]), space)
    return space["h"]


@lru_cache(None)
def _pure(body, holes):
    """The function for a node: its inputs are the holes, in order. If the last operation of a compound is not a
    pure one, the function gives that operation's inputs."""
    lines, result = [f"def h({','.join(f'h{i}' for i in range(holes))}):"], f"t{len(body) - 1}"
    for j, (_, op, *operands) in enumerate(body):
        values = [x if isinstance(x, str) else str(x[0]) if len(x) == 1 else f"t{x[1]}" for x in operands]
        if op not in FORMULA:
            result = f"({','.join(values)},)"
            break
        if op in ("div", "rem"):
            lines.append(f" if {values[1]}==0: raise Stop('div0')")
        lines.append(f" t{j}={_formula(op, values)}")
    space = {"Stop": Stop}
    exec("\n".join(lines + [f" return {result}"]), space)
    return space["h"]


class Code:
    """Decoded from bytes. `tables` maps a table id to (kinds of the holes, body) for each compound."""

    def __init__(self, data, tables=None):
        self.machine, form = data[0] & 3, data[0] >> 2 & 3
        if self.machine > 2 or form > 1:
            raise Refused("form")
        self.at, table = 1, []
        if data[0] & 16:
            table, self.at = tables[data[1:5]], 5
        self.data = data
        self.slots = 0 if self.machine == 2 else self.leb()
        count = self.leb()
        self.slots = count if self.machine == 2 else self.slots
        self.bit = 8 * self.at if form == 1 else None
        names = NAMES[self.machine]
        total = len(names) + len(table)
        self.code = []
        for _ in range(count):
            op = self.number(total)
            if op >= total:
                raise Refused("operation")
            if op < len(names):
                kinds = SHAPE[self.machine].get(names[op], "")
                body = ((names[op], *(f"h{i}" for i in range(len(kinds)))),)
            else:
                kinds, body = table[op - len(names)]
            operands, tags = [], []
            for k in kinds:
                tag = k == "i"
                if k == "s":
                    if self.bit is None:
                        v = self.leb()
                        tag, v = v & 1, v >> 1
                    else:
                        tag = self.take(1)
                        v = self.group() if tag else self.take(self.wide(self.slots))
                else:
                    v = self.leb() if self.bit is None else self.group() if tag else self.take(self.wide(self.slots))
                if tag:
                    if v > 2 ** 64 - 1:
                        raise Refused("number")
                    v = -(v // 2) - 1 if v % 2 else v // 2
                elif v >= self.slots:
                    raise Refused("slot")
                operands.append(v)
                tags.append(bool(tag))
            self.code.append((tuple((self.machine, *ins) for ins in body), tuple(operands), tuple(tags)))
        self.prepare()

    def leb(self):
        v = shift = 0
        while True:
            if self.at >= len(self.data) or shift > 63:
                raise Refused("end")
            b = self.data[self.at]
            self.at += 1
            v += (b % 128) << shift
            shift += 7
            if b < 128:
                return v

    @staticmethod
    def wide(n):
        return max(1, (n - 1).bit_length())

    def take(self, n):
        if self.bit + n > 8 * len(self.data):
            raise Refused("end")
        v = 0
        for _ in range(n):
            v = 2 * v + (self.data[self.bit >> 3] >> (7 - (self.bit & 7)) & 1)
            self.bit += 1
        return v

    def group(self):
        v = shift = 0
        while True:
            g = self.take(4)
            v += (g % 8) << shift
            shift += 3
            if g < 8:
                return v
            if shift > 66:
                raise Refused("number")

    def number(self, limit):
        return self.leb() if self.bit is None else self.take(self.wide(limit))

    def prepare(self):
        if self.machine == 2:
            self.plan = []
            users = [[] for _ in self.code]
            for i, (body, operands, tags) in enumerate(self.code):
                op = body[-1][1]
                fn = _pure(body, len(operands)) if len(body) > 1 or op in FORMULA else None
                for port, (v, tag) in enumerate(zip(operands, tags)):
                    if not tag:
                        users[v].append((i, port))
                self.plan.append((op, fn, len(body), operands, tags))
            self.users = users
            return
        target, stack = {}, []
        for i, (body, _, _) in enumerate(self.code):
            op = body[-1][1]
            if op == "loop":
                stack.append(("loop", i, []))
            elif op == "if":
                stack.append(("if", i, []))
            elif op == "while":
                inner = [x for x in stack if x[0] == "loop"]
                if not inner:
                    raise Refused("while")
                inner[-1][2].append(i)
            elif op == "else":
                if not stack or stack[-1][0] != "if":
                    raise Refused("else")
                target[stack.pop()[1]] = i + 1
                stack.append(("else", i, []))
            elif op == "end":
                if not stack:
                    raise Refused("end")
                what, start, exits = stack.pop()
                target[i] = start + 1 if what == "loop" else i + 1
                target.update({j: i + 1 for j in exits} if what == "loop" else {start: i + 1})
        if stack:
            raise Refused("open")
        self.plan = [(_sequential(body, tags), operands, target.get(i), len(body))
                     for i, (body, operands, tags) in enumerate(self.code)]

    def run(self, args=(), mem=(), limit=100_000):
        m = list(mem)
        try:
            result = self.flow(args, m, limit) if self.machine == 2 else self.sequence(args, m, limit)
        except Stop as stop:
            return str(stop), None, None
        return "ok", result, tuple(m)

    def sequence(self, args, m, limit):
        r = (list(args) + [0] * self.slots)[:max(self.slots, len(args))]
        s, pc, steps, plan = [], 0, 0, self.plan
        n = len(plan)
        try:
            while pc < n:
                h, o, t, k = plan[pc]
                steps += k
                if steps > limit:
                    body, operands, tags = self.code[pc]
                    for ins in body[:limit - steps + k]:    # the parts of a compound that still fit
                        _sequential((ins,), tags)(s, r, m, operands, t)
                    raise Stop("limit")
                pc += 1
                j = h(s, r, m, o, t)
                if j is not None:
                    pc = j
        except Done as done:
            return done.args[0]
        except IndexError:
            raise Stop("underflow") from None
        raise Stop("limit" if steps >= limit else "end")

    def flow(self, args, m, limit):
        plan, users, steps, results = self.plan, self.users, 0, []
        queues = [[deque() for _ in p[3]] for p in plan]
        memory = [None] * len(plan)
        ready = [i for i, p in enumerate(plan) if all(p[4])]

        def head(i, port):
            _, _, _, operands, tags = plan[i]
            return operands[port] if tags[port] else queues[i][port][0]

        def wants(i):
            """Ports to take now, or None."""
            op, _, _, operands, tags = plan[i]
            q = queues[i]
            if all(tags):
                return None
            if op in ("carry", "inv") and memory[i] is None:
                ports = (1,)
            elif op in ("carry", "inv", "merge"):
                if not (tags[0] or q[0]):
                    return None
                c = head(i, 0)
                ports = (0, 1 if c else 2) if op == "merge" else (0, 2) if op == "carry" and c else (0,)
            else:
                ports = range(len(operands))
            for p in ports:
                if not (tags[p] or q[p]):
                    return None
            return None if all(tags[p] for p in ports) else ports

        while ready:
            i = ready.pop()
            op, fn, k, operands, tags = plan[i]
            ports = range(len(operands)) if all(tags) else wants(i)
            if ports is None:
                continue
            steps += k
            if steps > limit:
                raise Stop("limit")
            v = {}
            for p in ports:
                v[p] = operands[p] if tags[p] else queues[i][p].popleft()
            if fn:
                v = out = fn(*v.values())
            if op in FORMULA:
                pass
            elif op in ("carry", "inv"):
                if memory[i] is None:
                    out = v[1]
                    memory[i] = [out]
                elif v[0]:
                    out = v[2] if op == "carry" else memory[i][0]
                else:
                    memory[i] = out = None
            elif op in ("steer_t", "steer_f"):
                out = v[1] if bool(v[0]) is (op == "steer_t") else None
            elif op == "merge":
                out = v[1] if v[0] else v[2]
            elif op in ("load", "store"):
                if v[0] < 0 or v[0] >= len(m):
                    raise Stop("address")
                out = m[v[0]] if op == "load" else 0
                if op == "store":
                    m[v[0]] = v[1]
            elif op == "arg":
                out = args[v[0]] if 0 <= v[0] < len(args) else 0
            else:
                results.append(v[0])
                out = None
            if out is not None:
                for j, port in users[i]:
                    queues[j][port].append(out)
                    ready.append(j)
            if not all(tags):
                ready.append(i)
        if not results:
            raise Stop("stuck")
        return results[-1]

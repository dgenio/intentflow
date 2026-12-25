"""One set of integer operations and three machines that run it: stack, register, dataflow.

Values are signed 64-bit integers. add, sub, mul and shl wrap. div and rem round down (rem has the sign of the
divisor); dividing by zero traps; the smallest integer divided by -1 wraps to itself. Shift counts are taken
modulo 64 and shr keeps the sign. lt and eq give 1 or 0. sel(c, a, b) is a if c is not zero, else b.
load and store address whole words; an address outside the memory traps.

A run ends as `ok`, as a trap (`div0`, `address`, `underflow`, `end`, `stuck`) or as `limit`. The limit counts base
operations, so it does not depend on which compounds a program was written with. The operation that traps is counted.
"""
from collections import deque
from dataclasses import dataclass

HALF, MASK = 1 << 63, (1 << 64) - 1
LIMIT = 100_000


class Trap(Exception):
    pass


class Invalid(Exception):
    """The program is refused before it runs."""


def wrap(v):
    return (v + HALF & MASK) - HALF


def _div(a, b):
    if b == 0:
        raise Trap("div0")
    return wrap(a // b)


def _rem(a, b):
    if b == 0:
        raise Trap("div0")
    return a % b


PURE = {
    "add": lambda a, b: wrap(a + b), "sub": lambda a, b: wrap(a - b), "mul": lambda a, b: wrap(a * b),
    "div": _div, "rem": _rem, "and": lambda a, b: a & b, "or": lambda a, b: a | b, "xor": lambda a, b: a ^ b,
    "shl": lambda a, b: wrap(a << (b & 63)), "shr": lambda a, b: a >> (b & 63),
    "lt": lambda a, b: int(a < b), "eq": lambda a, b: int(a == b), "sel": lambda c, a, b: a if c else b,
}
ARITY = {op: 3 if op == "sel" else 2 for op in PURE}
CONTROL = ("if", "else", "loop", "while", "end", "ret")

# Operand kinds: x = slot number, i = immediate, s = slot (register or node) or immediate.
# An immediate is written as a 1-tuple, so 3 is slot three and (3,) is the number three.
STACK = {"const": "i", "get": "x", "set": "x", **{op: "" for op in PURE}, "load": "", "store": "",
         **{op: "" for op in CONTROL}}
REGISTER = {"mov": "xs", **{op: "x" + "s" * n for op, n in ARITY.items()}, "load": "xs", "store": "ss",
            "if": "s", "else": "", "loop": "", "while": "s", "end": "", "ret": "s"}
FLOW = {"arg": "i", **{op: "s" * n for op, n in ARITY.items()}, "load": "ss", "store": "sss",
        "steer_t": "ss", "steer_f": "ss", "carry": "sss", "inv": "ss", "merge": "sss", "out": "s"}
SIGNATURES = {"stack": STACK, "register": REGISTER, "flow": FLOW}


@dataclass(frozen=True)
class Program:
    """`code` is a tuple of (op, operand, ...). An op `#k` is entry k of `table`, a compound."""
    kind: str
    nslots: int
    code: tuple
    table: object = None

    def flat(self):
        """The base operations, and for each whether it starts a dispatch (compounds run as their exact expansion)."""
        if self.table is None:
            return list(self.code), [True] * len(self.code)
        return self.table.expand(self)


def links(code):
    """Where each control operation goes. `while` leaves the nearest loop when its value is zero."""
    to, opened = {}, []
    for i, (op, *_) in enumerate(code):
        if op in ("if", "loop"):
            opened.append([op, i, []])
        elif op == "while":
            loop = next((o for o in reversed(opened) if o[0] == "loop"), None)
            if loop is None:
                raise Invalid("while outside a loop")
            loop[2].append(i)
        elif op == "else":
            if not opened or opened[-1][0] != "if":
                raise Invalid("else without if")
            to[opened[-1][1]] = i + 1
            opened[-1] = ["else", i, []]
        elif op == "end":
            if not opened:
                raise Invalid("end without start")
            kind, start, exits = opened.pop()
            to[i] = start + 1 if kind == "loop" else i + 1
            for j in exits if kind == "loop" else [start]:
                to[j] = i + 1
    if opened:
        raise Invalid("missing end")
    return to


class Machine:
    """Bounded execution one operation at a time. Runs are deterministic, so replay is running again."""

    def __init__(self, program, args=(), mem=(), limit=LIMIT):
        self.program, self.code = program, program.flat()[0]
        self.args, self.mem, self.limit = list(args), list(mem), limit
        self.steps, self.status, self.result = 0, "running", None
        self.hits = [0] * len(self.code)
        self.start()

    def step(self):
        if self.status == "running":
            if self.steps >= self.limit:
                self.status = "limit"
            else:
                try:
                    self.fire()
                except Trap as trap:
                    self.status = str(trap)
        return self.status == "running"

    def run(self):
        while self.step():
            pass
        return self.outcome()

    def outcome(self):
        """What a caller can see. A run that did not finish has no result and no memory."""
        return (self.status, self.result, tuple(self.mem)) if self.status == "ok" else (self.status, None, None)

    def _address(self, a):
        if not 0 <= a < len(self.mem):
            raise Trap("address")
        return a


def replay(program, args, mem, steps, limit=LIMIT):
    """The machine as it was after `steps` operations."""
    m = MACHINES[program.kind](program, args, mem, limit)
    while m.steps < steps and m.step():
        pass
    return m


class Sequential(Machine):
    """What stack and register share: slots, a program counter and structured control."""

    def start(self):
        self.slots = (self.args + [0] * self.program.nslots)[:max(self.program.nslots, len(self.args))]
        self.pc, self.to = 0, links(self.code)

    def fire(self):
        if self.pc >= len(self.code):
            raise Trap("end")
        at = self.pc
        self.steps += 1
        self.hits[at] += 1
        op, *operands = self.code[at]
        self.pc += 1
        self.execute(op, operands, at)

    def control(self, op, value, at):
        if op == "ret":
            self.result, self.status = value, "ok"
        elif op in ("else", "end") or op in ("if", "while") and value == 0:
            self.pc = self.to[at]


class Stack(Sequential):
    def start(self):
        super().start()
        self.stack = []

    def inspect(self):
        return {"pc": self.pc, "next": self.code[self.pc:self.pc + 1], "stack": self.stack[:], "slots": self.slots[:],
                "steps": self.steps, "status": self.status}

    def pop(self):
        if not self.stack:
            raise Trap("underflow")
        return self.stack.pop()

    def execute(self, op, operands, at):
        if op == "const":
            self.stack.append(operands[0][0])
        elif op == "get":
            self.stack.append(self.slots[operands[0]])
        elif op == "set":
            self.slots[operands[0]] = self.pop()
        elif op in PURE:
            values = [self.pop() for _ in range(ARITY[op])][::-1]
            self.stack.append(PURE[op](*values))
        elif op == "load":
            self.stack.append(self.mem[self._address(self.pop())])
        elif op == "store":
            value, address = self.pop(), self.pop()
            self.mem[self._address(address)] = value
        else:
            self.control(op, self.pop() if op in ("if", "while", "ret") else None, at)


class Register(Sequential):
    def inspect(self):
        return {"pc": self.pc, "next": self.code[self.pc:self.pc + 1], "slots": self.slots[:],
                "steps": self.steps, "status": self.status}

    def value(self, s):
        return s[0] if isinstance(s, tuple) else self.slots[s]

    def execute(self, op, operands, at):
        if op == "mov":
            self.slots[operands[0]] = self.value(operands[1])
        elif op in PURE:
            self.slots[operands[0]] = PURE[op](*map(self.value, operands[1:]))
        elif op == "load":
            self.slots[operands[0]] = self.mem[self._address(self.value(operands[1]))]
        elif op == "store":
            address, value = map(self.value, operands)
            self.mem[self._address(address)] = value
        else:
            self.control(op, self.value(operands[0]) if operands else None, at)


class Flow(Machine):
    """Nodes fire when their inputs have arrived; the order of the nodes in the program means nothing.

    Every arc is a queue. A round fires every node that is ready, and what they send arrives in the next round. An
    immediate input is always there, but a firing must take at least one arrived value; only a node whose inputs are
    all immediate fires without, and once. load and store take a last input that carries order and not data. Accesses
    that a program leaves unordered happen in node order within a round.
    steer_t(c, v) passes v on if c is not zero, steer_f if it is. merge(c, a, b) takes a or b. carry(c, first, next)
    sends `first`, then `next` for as long as c is not zero, then starts over; inv(c, v) repeats v in the same way.
    The run is `ok` when nothing can fire and `out` has received a value.
    """

    def start(self):
        n = len(self.code)
        self.users = [[] for _ in range(n)]
        self.queues = []
        for i, (op, *operands) in enumerate(self.code):
            self.queues.append([deque() for _ in operands])
            for port, s in enumerate(operands):
                if not isinstance(s, tuple):
                    if not 0 <= s < n:
                        raise Invalid("no such node")
                    self.users[s].append((i, port))
        self.state = [None] * n     # carry and inv: None before the first value; other nodes: True once fired
        self.sent, self.touched = [], set(range(n))
        self.rounds = self.waiting = self.peak = self.traffic = 0
        self.deliver()

    def inspect(self):
        waiting = {i: [list(q) for q in qs] for i, qs in enumerate(self.queues) if any(qs)}
        return {"round": self.rounds, "ready": self.todo[:], "waiting": waiting, "steps": self.steps,
                "status": self.status}

    def ports(self, i):
        """The inputs that node i needs next, or None if it is not ready."""
        op, *operands = self.code[i]
        have = [isinstance(s, tuple) or bool(q) for s, q in zip(operands, self.queues[i])]
        if all(isinstance(s, tuple) for s in operands):
            return None if self.state[i] else range(len(operands))
        if op in ("carry", "inv") and self.state[i] is None:
            need = [1]
        elif op in ("carry", "merge", "inv"):
            need = [0]
            if have[0] and op != "inv":
                need += [1] if op == "merge" and self.peek(i, 0) else [2] if op == "merge" or self.peek(i, 0) else []
        else:
            need = range(len(operands))
        takes_one = any(not isinstance(operands[p], tuple) for p in need)
        return need if takes_one and all(have[p] for p in need) else None

    def peek(self, i, port):
        s = self.code[i][1 + port]
        return s[0] if isinstance(s, tuple) else self.queues[i][port][0]

    def fire(self):
        i = self.todo.pop(0)
        self.steps += 1
        self.hits[i] += 1
        need = self.ports(i)
        taken = {p: self.peek(i, p) for p in need}
        for p in need:
            if self.queues[i][p]:
                self.queues[i][p].popleft()
                self.waiting -= 1
                self.traffic += 1
        value = self.compute(i, self.code[i][0], taken)
        if value is not None:
            self.sent += [(user, port, value) for user, port in self.users[i]]
        self.touched.add(i)
        if not self.todo:
            self.deliver()

    def deliver(self):
        """End of a round: let the results arrive, then list what is ready. If nothing is, the run is over."""
        for user, port, value in self.sent:
            self.queues[user][port].append(value)
            self.touched.add(user)
        self.waiting += len(self.sent)
        self.traffic += len(self.sent)
        self.peak = max(self.peak, self.waiting)
        self.todo = [i for i in sorted(self.touched) if self.ports(i) is not None]
        self.sent, self.touched = [], set()
        if self.todo:
            self.rounds += 1
        else:
            self.status = "stuck" if self.result is None else "ok"

    def compute(self, i, op, v):
        if op in ("carry", "inv"):
            if self.state[i] is None:
                self.state[i] = (v[1],)
                return v[1]
            if v[0] == 0:
                self.state[i] = None
                return None
            return v[2] if op == "carry" else self.state[i][0]
        self.state[i] = True
        if op == "arg":
            return self.args[v[0]] if 0 <= v[0] < len(self.args) else 0
        if op in PURE:
            return PURE[op](*(v[p] for p in range(ARITY[op])))
        if op == "load":
            return self.mem[self._address(v[0])]
        if op == "store":
            self.mem[self._address(v[0])] = v[1]
            return 0
        if op == "merge":
            return v[1] if v[0] else v[2]
        if op == "out":
            self.result = v[0]
            return None
        return v[1] if (v[0] != 0) == (op == "steer_t") else None


MACHINES = {"stack": Stack, "register": Register, "flow": Flow}


def run(program, args=(), mem=(), limit=LIMIT):
    return MACHINES[program.kind](program, args, mem, limit).run()

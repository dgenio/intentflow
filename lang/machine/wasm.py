"""WebAssembly as the established target, run by wasmtime if it is installed (optional).

`direct` compiles a stack or register program to one wasm function. `interpreter` writes an interpreter in wasm for a
set of programs: one handler per instruction form, one indirect jump per instruction, a compound is one handler. This
gives wall-clock numbers that are not dominated by Python. Both keep the semantics of core.py: rounding division,
checked addresses, no undefined shifts. Runs are not step-limited here, and the stack is not checked for underflow.
"""
from .core import ARITY, PURE, SIGNATURES, links

SLOTS, CODE, DATA, COPY, WORD = 1024, 8192, 65536, 131072, 8     # byte addresses
HELPERS = """
 (func $div (param $a i64) (param $b i64) (result i64) (local $q i64)
  (if (i64.eq (local.get $b) (i64.const -1)) (then (return (i64.sub (i64.const 0) (local.get $a)))))
  (local.set $q (i64.div_s (local.get $a) (local.get $b)))
  (if (result i64) (i32.and (i64.ne (i64.mul (local.get $q) (local.get $b)) (local.get $a))
       (i64.lt_s (i64.xor (local.get $a) (local.get $b)) (i64.const 0)))
   (then (i64.sub (local.get $q) (i64.const 1))) (else (local.get $q))))
 (func $rem (param $a i64) (param $b i64) (result i64)
  (i64.sub (local.get $a) (i64.mul (call $div (local.get $a) (local.get $b)) (local.get $b))))
 (func $at (param $a i64) (result i32)
  (if (i64.ge_u (local.get $a) (i64.const 64)) (then unreachable))
  (i32.add (i32.const 65536) (i32.shl (i32.wrap_i64 (local.get $a)) (i32.const 3))))
"""
WAT = {"add": "i64.add", "sub": "i64.sub", "mul": "i64.mul", "div": "call $div", "rem": "call $rem", "and": "i64.and",
       "or": "i64.or", "xor": "i64.xor", "shl": "i64.shl", "shr": "i64.shr_s"}


def _pure(op, v):
    if op in ("lt", "eq"):
        return f"(i64.extend_i32_u (i64.{'lt_s' if op == 'lt' else 'eq'} {v[0]} {v[1]}))"
    if op == "sel":
        return f"(select {v[1]} {v[2]} (i64.ne {v[0]} (i64.const 0)))"
    return f"({WAT[op]} {v[0]} {v[1]})"


class Handler:
    """The text of one handler or of a whole program: `read` and `write` say where slots and immediates live."""

    def __init__(self, stack, read, write):
        self.stack, self.read, self.write, self.lines, self.virtual, self.n = stack, read, write, [], [], 0

    def new(self, value):
        self.n += 1
        self.lines.append(f"(local.set $v{self.n} {value})")
        return f"(local.get $v{self.n})"

    def pop(self):
        if self.virtual:
            return self.virtual.pop()
        self.lines.append("(local.set $sp (i32.sub (local.get $sp) (i32.const 8)))")
        return self.new("(i64.load (local.get $sp))")

    def flush(self):
        for v in self.virtual:
            self.lines += [f"(i64.store (local.get $sp) {v})", "(local.set $sp (i32.add (local.get $sp) (i32.const 8)))"]
        self.virtual = []

    def add(self, op, xs):
        """Emit one operation. For a control operation, return its test value (or None)."""
        if op in ("const", "get"):
            self.virtual.append(self.new(self.read(xs[0], op == "const")))
        elif op == "set":
            self.lines.append(self.write(xs[0], self.pop()))
        elif op == "mov":
            self.lines.append(self.write(xs[0], self.read(xs[1])))
        elif op in PURE or op == "load":
            n = ARITY.get(op, 1)
            values = [self.pop() for _ in range(n)][::-1] if self.stack else [self.read(x) for x in xs[1:]]
            value = f"(i64.load (call $at {values[0]}))" if op == "load" else _pure(op, values)
            if self.stack:
                self.virtual.append(self.new(value))
            else:
                self.lines.append(self.write(xs[0], value))
        elif op == "store":
            v, a = (self.pop(), self.pop()) if self.stack else (self.read(xs[1]), self.read(xs[0]))
            self.lines.append(f"(i64.store (call $at {a}) {v})")
        elif op in ("if", "while", "ret"):
            return self.pop() if self.stack else self.read(xs[0])


def _function(name, h, body, extra=""):
    locals_ = "".join(f"(local $v{i} i64)" for i in range(1, h.n + 1))
    return f"(func ${name} (result i64) (local $sp i32) {extra} {locals_}\n" + "\n".join(body) + "\nunreachable)\n"


def direct(program, name):
    """Structured control becomes wasm blocks. Slots become wasm locals."""
    read = lambda x, _=None: f"(i64.const {x[0]})" if isinstance(x, tuple) else f"(local.get $r{x})"
    h = Handler(program.kind == "stack", read, lambda x, v: f"(local.set $r{x} {v})")
    h.lines += [f"(local.set $r{i} (i64.load (i32.const {SLOTS + WORD * i})))" for i in range(program.nslots)]
    open_ = []
    for op, *xs in program.flat()[0]:
        test = h.add(op, xs)
        if op == "if":
            h.lines.append(f"(if (i64.ne {test} (i64.const 0)) (then")
            open_.append("))")
        elif op == "else":
            h.lines.append(") (else")
        elif op == "loop":
            h.lines.append(f"(block $out{len(open_)} (loop $top{len(open_)}")
            open_.append(f"(br $top{len(open_)})))")
        elif op == "while":
            depth = max(i for i, end in enumerate(open_) if end != "))")
            h.lines.append(f"(br_if $out{depth} (i64.eqz {test}))")
        elif op == "end":
            h.lines.append(open_.pop())
        elif op == "ret":
            h.lines.append(f"(return {test})")
    return _function(name, h, h.lines, "".join(f"(local $r{i} i64)" for i in range(program.nslots)))


def _form(program, ins):
    """What decides the handler: the body and which operands are immediates."""
    op, *xs = ins
    kinds = SIGNATURES[program.kind].get(op)
    body = ((op, *(f"h{i}" for i in range(len(kinds)))),) if kinds is not None else program.table.body(op)
    return body, tuple(isinstance(x, tuple) for x in xs)


def interpreter(programs, name):
    """One function that runs any of `programs` after `load_code` has put it at CODE."""
    forms = {f: i for i, f in enumerate(dict.fromkeys(_form(p, ins) for p in programs for ins in p.code))}
    handlers, most = [], 0
    for (body, tags) in forms:
        cell = lambda x: (f"(i32.load offset={WORD * (1 + int(x[1:]))} (local.get $pc))" if isinstance(x, str) else
                          f"(i32.const {SLOTS + WORD * x})")

        def read(x, _=None):
            if isinstance(x, str) and tags[int(x[1:])]:
                return f"(i64.load offset={WORD * (1 + int(x[1:]))} (local.get $pc))"
            return f"(i64.const {x[0]})" if isinstance(x, tuple) else f"(i64.load {cell(x)})"
        h = Handler(programs[0].kind == "stack", read, lambda x, v: f"(i64.store {cell(x)} {v})")
        target = f"(i32.load offset={WORD * (1 + len(tags))} (local.get $pc))"
        follow = f"(i32.add (local.get $pc) (i32.const {WORD * (2 + len(tags))}))"
        for op, *xs in body:
            test = h.add(op, xs)
        h.flush()
        if op == "ret":
            h.lines.append(f"(return {test})")
        elif op in ("if", "while"):
            h.lines.append(f"(local.set $pc (select {target} {follow} (i64.eqz {test})))")
        else:
            h.lines.append(f"(local.set $pc {target if op in ('else', 'end') else follow})")
        handlers.append("\n".join(h.lines) + "\n(br $next)")
        most = max(most, h.n)
    n = len(forms)
    text = "(loop $next\n" + "".join(f"(block $h{i}\n" for i in reversed(range(n)))
    text += "(br_table " + " ".join(f"$h{i}" for i in range(n)) + " (i32.load (local.get $pc))))\n"
    text += ")\n".join(handlers[:-1] + [handlers[-1]]) + ")\n"
    start = [f"(local.set $pc (i32.const {CODE}))", f"(local.set $sp (i32.const {SLOTS + 2048}))"]
    h.n = most
    return _function(name, h, start + [text], "(local $pc i32)"), forms


def code_words(program, forms):
    """The program as the interpreter reads it: handler number, operands, jump target; eight bytes each."""
    to = links([(program.table.body(ins[0])[-1][0],) if ins[0][0] == "#" else ins for ins in program.code])
    at, starts = CODE, []
    for ins in program.code + ((),):
        starts.append(at)
        at += WORD * (1 + len(ins))
    out = []
    for i, ins in enumerate(program.code):
        out.append(forms[_form(program, ins)])
        out += [x[0] if isinstance(x, tuple) else SLOTS + WORD * x for x in ins[1:]]
        out.append(starts[to.get(i, i + 1)])
    return b"".join(v.to_bytes(8, "little", signed=True) for v in out)


class Module:
    """The functions of `texts` ({name: wat}) and a loop that repeats one of them on a fresh memory."""

    def __init__(self, texts):
        import wasmtime
        self.w = wasmtime
        repeat = "".join(f"""(func (export "{n}") (param $n i32) (result i64) (local $r i64)
          (loop $again
           (memory.copy (i32.const {DATA}) (i32.const {COPY}) (i32.const 512))
           (memory.copy (i32.const {SLOTS}) (i32.const {COPY + 512}) (i32.const 512))
           (local.set $r (call ${n}))
           (br_if $again (local.tee $n (i32.sub (local.get $n) (i32.const 1)))))
          (local.get $r))""" for n in texts)
        self.store = wasmtime.Store()
        module = wasmtime.Module(self.store.engine, f'(module (memory (export "mem") 4) {HELPERS} {"".join(texts.values())} {repeat})')
        self.exports = wasmtime.Instance(self.store, module, []).exports(self.store)
        self.mem = self.exports["mem"]

    def run(self, name, args, mem, code=b"", times=1):
        """(status, result, memory) of the last repetition."""
        put = lambda values: b"".join(v.to_bytes(8, "little", signed=True) for v in values)
        slots = put(list(args) + [0] * (64 - len(args)))
        self.mem.write(self.store, put(mem) + slots, COPY)
        self.mem.write(self.store, code, CODE)
        try:
            result = self.exports[name](self.store, times)
        except self.w.Trap:
            return "trap", None, None
        data = self.mem.read(self.store, DATA, DATA + 512)
        return "ok", result, tuple(int.from_bytes(data[i:i + 8], "little", signed=True) for i in range(0, 512, 8))

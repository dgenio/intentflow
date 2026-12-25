"""Three encodings that know nothing about the machine: they see opcodes and operand kinds from its signature.

byte     one byte per opcode, 7 bits per byte for numbers
packed   the fewest whole bits per opcode and slot, 3 bits per group for immediates
range    adaptive binary arithmetic coding; each symbol is predicted from the opcode before it, and the counts can
         start from other programs (`Model`)

A program is: one byte for machine, form and whether a table is used; the table's id if so; the number of slots
(except for flow, where slots are nodes); the number of instructions; the instructions.
"""
from collections import defaultdict

from .core import SIGNATURES, Invalid, Program

KINDS = list(SIGNATURES)
FORMS = ("byte", "packed", "range")


class UnknownTable(Exception):
    """The receiver does not have the compounds. The sender must expand the program: see `encode_for`."""


def zigzag(v):
    return v << 1 if v >= 0 else (-v << 1) - 1


def unzigzag(u):
    return u >> 1 if u & 1 == 0 else -(u + 1 >> 1)


def leb(u):
    out = bytearray()
    while u > 127:
        out.append(u & 127 | 128)
        u >>= 7
    return bytes(out) + bytes([u])


def signature(kind, table):
    """Opcodes in order with their operand kinds: the base operations, then the compounds of the table."""
    return {**SIGNATURES[kind], **({f"#{i}": k for i, k in enumerate(table.kinds)} if table else {})}


def width(n):
    return max(1, (n - 1).bit_length())


class Bytes:
    def __init__(self, data=b"", at=0, **_):
        self.data, self.at = bytearray(data), at

    def put(self, v, kind, ctx, limit):
        self.data += leb(v)

    def get(self, kind, ctx, limit):
        v = shift = 0
        while True:
            if self.at >= len(self.data) or shift > 63:
                raise Invalid("cut off")
            b = self.data[self.at]
            self.at += 1
            v |= (b & 127) << shift
            shift += 7
            if b < 128:
                return v

    def finish(self):
        return bytes(self.data)


class Bits:
    """`limit` is the number of possible values, or None for an immediate."""

    def __init__(self, data=b"", at=0, **_):
        self.bits, self.at = "".join(f"{b:08b}" for b in data[at:]), 0

    def put(self, v, kind, ctx, limit):
        if limit:
            self.bits += f"{v:0{width(limit)}b}"
            return
        while True:
            self.bits += f"{(v > 7) * 8 + (v & 7):04b}"
            v >>= 3
            if not v:
                return

    def take(self, n):
        self.at += n
        if self.at > len(self.bits):
            raise Invalid("cut off")
        return int(self.bits[self.at - n:self.at], 2)

    def get(self, kind, ctx, limit):
        if limit:
            return self.take(width(limit))
        v = shift = 0
        while True:
            group = self.take(4)
            v |= (group & 7) << shift
            shift += 3
            if group < 8:
                return v
            if shift > 66:
                raise Invalid("number too long")

    def finish(self):
        bits = self.bits + "0" * (-len(self.bits) % 8)
        return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))


class Model:
    """Counts of zeros and ones per context. Small counts keep it quick to adapt."""

    def __init__(self, start=None, cap=60):
        self.cap = cap
        self.counts = defaultdict(lambda: [1, 1], {k: v[:] for k, v in (start.counts if start else {}).items()})

    def chance_of_zero(self, ctx):
        a, b = self.counts[ctx]
        return min(4095, max(1, (a * 4096) // (a + b)))

    def learn(self, ctx, bit):
        c = self.counts[ctx]
        c[bit] += 2
        if c[0] + c[1] > self.cap:
            c[:] = [c[0] + 1 >> 1, c[1] + 1 >> 1]


class RangeCoder:
    """Binary arithmetic coding with a 32-bit range. The end is cut to the shortest string that still decodes."""

    def __init__(self, data=None, model=None, adapt=True):
        self.model, self.adapt = Model(model), adapt
        self.low, self.range, self.size, self.data = 0, (1 << 32) - 1, 4, data
        if data is not None:
            self.value = int.from_bytes((data + bytes(4))[:4], "big")

    def code(self, ctx, bit=None):
        bound = (self.range >> 12) * self.model.chance_of_zero(ctx)
        if bit is None:
            bit = int(self.value >= bound)
            self.value -= bound * bit
        self.low += bound * bit
        self.range = self.range - bound if bit else bound
        while self.range < 1 << 24:
            if self.data is not None:
                self.value = self.value << 8 | (self.data[self.size] if self.size < len(self.data) else 0)
            self.low, self.range, self.size = self.low << 8, self.range << 8, self.size + 1
        if self.adapt:
            self.model.learn(ctx, bit)
        return bit

    def number(self, ctx, v=None):
        """A length in unary, then the bits below the leading one."""
        n = 0
        while self.code((ctx, n), None if v is None else int(n < v.bit_length())):
            n += 1
            if n > 66:
                raise Invalid("number too long")
        out = 1 if n else 0
        for i in reversed(range(n - 1)):
            out = out << 1 | self.code((ctx, n, out if n - i < 6 else i), None if v is None else v >> i & 1)
        return out

    def finish(self):
        for n in range(self.size + 1):
            unit = 1 << 8 * (self.size - n)
            v = -(-self.low // unit)
            if v * unit < self.low + self.range:
                return v.to_bytes(n, "big")


class Range:
    def __init__(self, data=None, at=0, model=None):
        self.coder = RangeCoder(data[at:] if data is not None else None, model)

    def put(self, v, kind, ctx, limit):
        self.coder.number(ctx, v)

    def get(self, kind, ctx, limit):
        return self.coder.number(ctx)

    def finish(self):
        return self.coder.finish()


WRITERS = {"byte": Bytes, "packed": Bits, "range": Range}


def _fields(kind, table, nslots, count, field):
    """The one description of the layout. `field(value or None, kind, ctx, limit)` writes or reads one number."""
    ops = list(signature(kind, table).items())
    limit = nslots if kind != "flow" else count
    before = "start"

    def walk(code):
        nonlocal before
        out = []
        for i in range(count):
            ins = code[i] if code else None
            op = field(names[ins[0]] if ins else None, "op", before, len(ops))
            if op >= len(ops):
                raise Invalid("no such operation")
            name, kinds = ops[op]
            operands = []
            for j, k in enumerate(kinds):
                s, ctx = ins[1 + j] if ins else None, (name, j)
                is_imm = k == "i"
                if k == "s":
                    is_imm = field(None if s is None else int(isinstance(s, tuple)), "tag", (ctx, "tag"), 2)
                if is_imm:
                    v = field(None if s is None else zigzag(s[0]), "imm", (ctx, "imm"), None)
                    if v >> 64:
                        raise Invalid("number too long")
                    operands.append((unzigzag(v),))
                else:
                    v = field(s, "slot", (ctx, "slot"), limit)
                    if v >= limit:
                        raise Invalid("no such slot")
                    operands.append(v)
            out.append((name, *operands))
            before = name
        return tuple(out)

    names = {name: i for i, (name, _) in enumerate(ops)}
    return walk


def _write(program, form, out):
    """In byte form the tag of an `s` operand is the lowest bit of its number, so it costs no extra byte."""
    tag, seen = [], 0

    def field(v, k, ctx, limit):
        nonlocal seen
        if form == "byte" and k == "tag":
            tag.append(v)
        elif form == "range" and k == "slot" and program.kind == "flow":
            out.put(zigzag(seen - v), k, ctx, limit)
        else:
            out.put(v << 1 | tag.pop() if tag else v, k, ctx, limit)
        seen += k == "op"
        return v
    _fields(program.kind, program.table, program.nslots, len(program.code), field)(program.code)
    return out


def encode(program, form="byte", model=None):
    head = bytes([KINDS.index(program.kind) | FORMS.index(form) << 2 | bool(program.table) << 4])
    head += program.table.id if program.table else b""
    head += (b"" if program.kind == "flow" else leb(program.nslots)) + leb(len(program.code))
    return head + _write(program, form, WRITERS[form](model=model)).finish()


def decode(data, tables=(), model=None):
    """`tables` are the compound tables that the receiver has."""
    if not data or data[0] & 3 >= len(KINDS) or data[0] >> 2 & 3 >= len(FORMS):
        raise Invalid("unknown header")
    kind, form, table, at = KINDS[data[0] & 3], FORMS[data[0] >> 2 & 3], None, 1
    if data[0] & 16:
        table = {t.id: t for t in tables}.get(data[1:5])
        if table is None:
            raise UnknownTable(data[1:5].hex())
        at = 5
    head = Bytes(data, at)
    nslots = head.get("n", None, None) if kind != "flow" else 0
    count = head.get("n", None, None)
    if count > 8 * len(data):
        raise Invalid("cut off")
    source = WRITERS[form](data, head.at, model=model)
    tag, seen = [], 0

    def field(_, k, ctx, limit):
        nonlocal seen
        if form == "byte" and k == "tag":
            tag.append(source.get(k, ctx, limit))
            return tag[0] & 1
        if tag:
            return tag.pop() >> 1
        v = source.get(k, ctx, limit)
        if form == "range" and k == "slot" and kind == "flow":
            v = seen - unzigzag(v)
            if v < 0:
                raise Invalid("no such slot")
        seen += k == "op"
        return v

    code = _fields(kind, table, nslots, count, field)(None)
    return Program(kind, nslots if kind != "flow" else count, code, table)


def encode_for(program, known, form="byte"):
    """Use the compounds only if the receiver has the same table; else send the base operations they stand for."""
    if program.table is not None and program.table.id not in known:
        code = program.flat()[0]
        program = Program(program.kind, len(code) if program.kind == "flow" else program.nslots, tuple(code))
    return encode(program, form)


def train(programs):
    """A model that has seen these programs."""
    model = None
    for p in programs:
        model = _write(p, "range", Range(model=model)).coder.model
    return model


def instruction_sizes(program):
    """Bytes of each instruction in byte form: what a machine fetches when it executes them."""
    sizes = []

    def field(v, k, ctx, limit):
        if k == "op":
            sizes.append(1)
        elif k != "tag":
            sizes[-1] += len(leb(v << 1 if "s" == ops[ctx[0][0]][ctx[0][1]] else v))
        return v
    ops = signature(program.kind, program.table)
    _fields(program.kind, program.table, program.nslots, len(program.code), field)(program.code)
    return sizes
